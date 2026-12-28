"""Fetch a single public HTML page with bounded, pinned connections."""

import asyncio
import logging
import ssl
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import h11

from podflow.core.event_log import event as log_event
from podflow.core.event_log import step, url_fields
from podflow.security.resource_probe import ProbeFailure, _parse_probe_target, _public_addresses

MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_HEADER_BYTES = 16 * 1024
MAX_REDIRECTS = 3
OVERALL_TIMEOUT = 8
IO_TIMEOUT = 2
REDIRECT_STATUSES = {301, 302, 303, 307, 308}


class FetchFailure(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class FetchedHtml:
    final_url: str
    body: bytes


def _target(url: str):
    if any(ord(char) < 33 or ord(char) == 127 for char in url) or len(url) > 2048:
        raise FetchFailure("invalid_url")
    try:
        parts, hostname, port = _parse_probe_target(url)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        path.encode("ascii")
        hostname.encode("ascii")
    except (ProbeFailure, UnicodeEncodeError) as exc:
        raise FetchFailure("invalid_url") from exc
    host = hostname.lower().rstrip(".")
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
                "drive.google.com", "docs.google.com"}:
        raise FetchFailure("unsupported_source")
    return parts, hostname, port, path


async def _read_event(reader: asyncio.StreamReader, connection: h11.Connection):
    while True:
        event = connection.next_event()
        if event is not h11.NEED_DATA:
            return event
        data = await asyncio.wait_for(reader.read(8192), timeout=IO_TIMEOUT)
        connection.receive_data(data)


async def _request(url: str):
    parts, hostname, port, path = _target(url)
    try:
        addresses = await _public_addresses(hostname, port)
    except ProbeFailure as exc:
        raise FetchFailure(exc.code) from exc
    context = ssl.create_default_context() if parts.scheme == "https" else None
    host_header = f"[{hostname}]" if ":" in hostname else hostname
    if parts.port:
        host_header += f":{parts.port}"
    certificate_error = False
    for address in addresses:
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(
                    address, port, ssl=context,
                    server_hostname=hostname if context else None,
                ),
                timeout=IO_TIMEOUT,
            )
            connection = h11.Connection(h11.CLIENT, max_incomplete_event_size=MAX_HEADER_BYTES)
            request = h11.Request(method="GET", target=path, headers=[
                ("Host", host_header), ("User-Agent", "PodFlow-Extraction/1"),
                ("Accept", "text/html"), ("Accept-Encoding", "identity"),
                ("Connection", "close"),
            ])
            writer.write(connection.send(request) + connection.send(h11.EndOfMessage()))
            await asyncio.wait_for(writer.drain(), timeout=IO_TIMEOUT)
            event = await _read_event(reader, connection)
            if not isinstance(event, h11.Response):
                raise FetchFailure("invalid_response")
            log_event("source.fetch.response", level=logging.DEBUG, status_code=event.status_code,
                      **url_fields(url))
            headers: dict[bytes, list[bytes]] = {}
            for name, value in event.headers:
                headers.setdefault(name.lower(), []).append(value)
            if sum(len(k) + sum(map(len, v)) for k, v in headers.items()) > MAX_HEADER_BYTES:
                raise FetchFailure("headers_too_large")
            if headers.get(b"cf-mitigated", [b""])[0].lower() == b"challenge":
                raise FetchFailure("browser_verification_required")
            if event.status_code in REDIRECT_STATUSES:
                locations = headers.get(b"location", [])
                if len(locations) != 1:
                    raise FetchFailure("invalid_redirect")
                return event.status_code, locations[0].decode("latin-1"), b""
            if event.status_code in {401, 403}:
                raise FetchFailure("authentication_required" if event.status_code == 401
                                   else "access_denied")
            if event.status_code != 200:
                raise FetchFailure("upstream_unavailable")
            types = headers.get(b"content-type", [])
            if len(types) != 1 or types[0].split(b";", 1)[0].strip().lower() != b"text/html":
                raise FetchFailure("unsupported_content_type")
            encodings = headers.get(b"content-encoding", [])
            if encodings and (len(encodings) != 1 or encodings[0].lower() != b"identity"):
                raise FetchFailure("unsupported_content_encoding")
            lengths = headers.get(b"content-length", [])
            if lengths and int(lengths[0]) > MAX_HTML_BYTES:
                raise FetchFailure("too_large")
            body = bytearray()
            while True:
                event = await _read_event(reader, connection)
                if isinstance(event, h11.Data):
                    body.extend(event.data)
                    if len(body) > MAX_HTML_BYTES:
                        raise FetchFailure("too_large")
                elif isinstance(event, h11.EndOfMessage):
                    return 200, None, bytes(body)
                else:
                    raise FetchFailure("invalid_response")
        except FetchFailure:
            raise
        except ssl.SSLCertVerificationError:
            certificate_error = True
            continue
        except (OSError, ssl.SSLError):
            continue
        except (h11.RemoteProtocolError, ValueError, UnicodeError) as exc:
            raise FetchFailure("invalid_response") from exc
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
    raise FetchFailure("certificate_error" if certificate_error else "connection_error")


async def fetch_html(url: str) -> FetchedHtml:
    try:
        async with asyncio.timeout(OVERALL_TIMEOUT):
            current = url
            for redirects in range(MAX_REDIRECTS + 1):
                parts, _, _, _ = _target(current)
                with step(
                    "source.fetch", level=logging.INFO, method="GET", hop=redirects,
                    **url_fields(current),
                ) as fields:
                    try:
                        status, location, body = await _request(current)
                    except FetchFailure as exc:
                        fields["failure_code"] = exc.code
                        raise
                    fields.update(status_code=status, response_bytes=len(body))
                if status == 200:
                    return FetchedHtml(urlunsplit(parts._replace(fragment="")), body)
                if redirects == MAX_REDIRECTS:
                    raise FetchFailure("too_many_redirects")
                next_url = urljoin(current, location)
                if parts.scheme == "https" and urlsplit(next_url).scheme != "https":
                    raise FetchFailure("insecure_redirect")
                current = next_url
    except TimeoutError as exc:
        raise FetchFailure("timeout") from exc
