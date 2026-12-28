"""Bounded URL availability checks with address validation before each connection."""

import asyncio
import ipaddress
import json
import logging
import re
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from podflow.core.event_log import event, step, url_fields

_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_MAX_REDIRECTS = 3
_MAX_HEADER_BYTES = 16_384
_TIMEOUT_SECONDS = 3.0
_TITLE_BYTES = 65_536


class _TitleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.parts: list[str] = []
        self.metadata_title: str | None = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and (attributes.get("property") or "").lower() == "og:title":
            self.metadata_title = attributes.get("content")
        elif tag == "meta" and (attributes.get("name") or "").lower() == "twitter:title":
            if not self.metadata_title:
                self.metadata_title = attributes.get("content")
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.parts.append(data)

    def title(self) -> str | None:
        value = self.metadata_title or "".join(self.parts)
        value = " ".join(value.split())
        return value[:500] or None


async def _read_title(
    reader: asyncio.StreamReader, chunked: bool, *, json_metadata: bool = False
) -> str | None:
    data = bytearray()
    try:
        async with asyncio.timeout(0.75):
            if chunked:
                while len(data) < _TITLE_BYTES:
                    line = await reader.readline()
                    if not line or len(line) > 128:
                        break
                    length = int(line.split(b";", 1)[0].strip(), 16)
                    if not length:
                        break
                    take = min(length, _TITLE_BYTES - len(data))
                    data.extend(await reader.readexactly(take))
                    if take != length:
                        break
                    if await reader.readexactly(2) != b"\r\n":
                        break
            else:
                while len(data) < _TITLE_BYTES:
                    chunk = await reader.read(min(8192, _TITLE_BYTES - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if b"</head" in data.lower():
                        break
    except (TimeoutError, ValueError, asyncio.IncompleteReadError):
        pass
    if json_metadata:
        try:
            value = json.loads(data.decode("utf-8"))
            title = value.get("title") if isinstance(value, dict) else None
            return " ".join(title.split())[:500] or None if isinstance(title, str) else None
        except (UnicodeDecodeError, ValueError):
            return None
    parser = _TitleParser()
    try:
        parser.feed(data.decode("utf-8", errors="replace"))
        return parser.title()
    except (ValueError, AssertionError):
        return None


class ProbeFailure(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _parse_probe_target(url: str):
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise ProbeFailure("invalid_url") from exc
    if parts.scheme not in {"http", "https"} or not hostname or parts.username or parts.password:
        raise ProbeFailure("invalid_url")
    expected_port = 443 if parts.scheme == "https" else 80
    if port not in {None, expected_port}:
        raise ProbeFailure("invalid_port")
    return parts, hostname, expected_port


async def _public_addresses(hostname: str, port: int) -> list[str]:
    try:
        ipaddress.ip_address(hostname)
        records = [(socket.AF_INET6 if ":" in hostname else socket.AF_INET, hostname)]
    except ValueError:
        loop = asyncio.get_running_loop()
        try:
            results = await loop.getaddrinfo(
                hostname, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
            )
        except OSError as exc:
            raise ProbeFailure("dns_error") from exc
        records = [(family, sockaddr[0]) for family, _, _, _, sockaddr in results]
    addresses = list(dict.fromkeys(address for _, address in records))
    if not addresses:
        raise ProbeFailure("dns_error")
    try:
        if any(
            not ipaddress.ip_address(address).is_global
            or ipaddress.ip_address(address).is_multicast
            or getattr(ipaddress.ip_address(address), "ipv4_mapped", None) is not None
            for address in addresses
        ):
            raise ProbeFailure("blocked_address")
    except ValueError as exc:
        raise ProbeFailure("blocked_address") from exc
    return addresses


async def _request_once(url: str) -> tuple[int, str | None, str | None]:
    parts, hostname, port = _parse_probe_target(url)
    addresses = await _public_addresses(hostname, port)
    context = ssl.create_default_context() if parts.scheme == "https" else None
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    try:
        path.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ProbeFailure("invalid_url") from exc
    host_header = f"[{hostname}]" if ":" in hostname else hostname
    if parts.port:
        host_header += f":{parts.port}"
    last_error = None
    certificate_error = False
    for address in addresses:
        writer = None
        try:
            reader, writer = await asyncio.open_connection(
                address,
                port,
                ssl=context,
                server_hostname=hostname if context else None,
                limit=_MAX_HEADER_BYTES,
            )
            writer.write(
                f"GET {path} HTTP/1.1\r\nHost: {host_header}\r\n"
                "User-Agent: PodFlow-Resource-Check/1\r\nAccept: */*\r\n"
                "Accept-Encoding: identity\r\n"
                "Connection: close\r\n\r\n".encode("ascii")
            )
            await writer.drain()
            status_line = await reader.readline()
            if len(status_line) > 8192 or not status_line.startswith(b"HTTP/"):
                raise ProbeFailure("invalid_response")
            try:
                status_code = int(status_line.split(b" ", 2)[1])
            except (IndexError, ValueError) as exc:
                raise ProbeFailure("invalid_response") from exc
            event("source.probe.response", level=logging.DEBUG, status_code=status_code,
                  **url_fields(url))
            used = len(status_line)
            location = None
            content_type = ""
            transfer_encoding = ""
            content_encoding = ""
            challenge = False
            while True:
                line = await reader.readline()
                used += len(line)
                if used > _MAX_HEADER_BYTES:
                    raise ProbeFailure("headers_too_large")
                if line in {b"\r\n", b"\n", b""}:
                    break
                name, separator, value = line.partition(b":")
                if separator and name.lower() == b"location":
                    location = value.decode("latin-1").strip()
                elif separator and name.lower() == b"content-type":
                    content_type = value.decode("latin-1").strip().lower()
                elif separator and name.lower() == b"transfer-encoding":
                    transfer_encoding = value.decode("latin-1").strip().lower()
                elif separator and name.lower() == b"content-encoding":
                    content_encoding = value.decode("latin-1").strip().lower()
                elif separator and name.lower() == b"cf-mitigated":
                    challenge = value.strip().lower() == b"challenge"
            if challenge:
                raise ProbeFailure("site_challenge")
            title = None
            is_youtube_metadata = (
                hostname == "www.youtube.com" and parts.path == "/oembed"
                and content_type.startswith("application/json")
            )
            if (
                200 <= status_code < 300
                and (content_type.startswith("text/html") or is_youtube_metadata)
                and content_encoding in {"", "identity"}
            ):
                title = await _read_title(
                    reader, transfer_encoding == "chunked", json_metadata=is_youtube_metadata
                )
                if title and title.casefold().replace("’", "'").rstrip(".") == (
                    "a quick browser check, then you're on your way"
                ):
                    raise ProbeFailure("site_challenge")
            return status_code, location, title
        except ProbeFailure:
            raise
        except ssl.SSLCertVerificationError as exc:
            certificate_error = True
            last_error = exc
        except (
            OSError,
            ssl.SSLError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            ValueError,
        ) as exc:
            last_error = exc
        finally:
            if writer is not None:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
    code = "certificate_error" if certificate_error else "connection_error"
    raise ProbeFailure(code) from last_error


async def check_url_available(url: str) -> str | None:
    """Return on a final 2xx response; raise a safe, non-sensitive reason otherwise."""
    _parse_probe_target(url)
    current = _youtube_oembed_url(url) or url
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            for redirects in range(_MAX_REDIRECTS + 1):
                with step(
                    "source.probe", level=logging.INFO, hop=redirects, method="GET",
                    **url_fields(current),
                ) as fields:
                    try:
                        status_code, location, title = await _request_once(current)
                    except ProbeFailure as exc:
                        fields["failure_code"] = exc.code
                        raise
                    fields["status_code"] = status_code
                if status_code in _REDIRECT_STATUSES and location:
                    if redirects == _MAX_REDIRECTS:
                        raise ProbeFailure("too_many_redirects")
                    current = urljoin(current, location)
                    continue
                if 200 <= status_code < 300:
                    return title
                raise ProbeFailure("http_unavailable")
    except TimeoutError as exc:
        raise ProbeFailure("timeout") from exc


def _youtube_oembed_url(url: str) -> str | None:
    """Use YouTube's public metadata endpoint only for recognized video URLs."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    video_id = None
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parts.path == "/watch":
            video_id = parse_qs(parts.query).get("v", [None])[0]
        elif parts.path.startswith(("/shorts/", "/embed/", "/live/")):
            video_id = parts.path.split("/")[2]
    elif host == "youtu.be":
        video_id = parts.path.lstrip("/").split("/")[0]
    if not video_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return None
    query = urlencode({"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"})
    return f"https://www.youtube.com/oembed?{query}"
