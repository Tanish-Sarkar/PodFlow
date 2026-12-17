import asyncio
import socket

import pytest

from podflow.security import resource_probe
from podflow.security.resource_probe import (
    ProbeFailure,
    _parse_probe_target,
    _public_addresses,
)


def test_probe_restricts_scheme_and_port():
    with pytest.raises(ProbeFailure, match="invalid_url"):
        _parse_probe_target("file:///etc/passwd")
    with pytest.raises(ProbeFailure, match="invalid_port"):
        _parse_probe_target("https://example.com:8443/")


def test_title_parser_prefers_metadata_and_limits_length():
    parser = resource_probe._TitleParser()
    parser.feed('<title>Fallback</title><meta property="og:title" content="Article &amp; video">')
    assert parser.title() == "Article & video"
    parser = resource_probe._TitleParser()
    parser.feed("<title>" + "x" * 600 + "</title>")
    assert len(parser.title()) == 500


def test_chunked_title_read_is_bounded():
    async def run():
        reader = asyncio.StreamReader()
        body = b"<title>Example title</title>"
        reader.feed_data(f"{len(body):x}\r\n".encode() + body + b"\r\n0\r\n\r\n")
        reader.feed_eof()
        return await resource_probe._read_title(reader, True)

    assert asyncio.run(run()) == "Example title"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abcdefghijk",
        "https://youtu.be/abcdefghijk",
        "https://youtube.com/shorts/abcdefghijk",
    ],
)
def test_youtube_video_uses_fixed_oembed_endpoint(monkeypatch, url):
    requests = []

    async def request(target):
        requests.append(target)
        return 200, None, "Video title"

    monkeypatch.setattr(resource_probe, "_request_once", request)
    assert asyncio.run(resource_probe.check_url_available(url)) == "Video title"
    assert requests[0].startswith("https://www.youtube.com/oembed?")
    assert "abcdefghijk" in requests[0]


def test_youtube_lookalike_host_is_not_rewritten():
    url = "https://youtube.com.attacker.example/watch?v=abcdefghijk"
    assert resource_probe._youtube_oembed_url(url) is None


def test_youtube_json_metadata_is_read():
    async def run():
        reader = asyncio.StreamReader()
        reader.feed_data(b'{"title":"A video & its title"}')
        reader.feed_eof()
        return await resource_probe._read_title(reader, False, json_metadata=True)

    assert asyncio.run(run()) == "A video & its title"


def test_challenge_header_is_not_treated_as_available(monkeypatch):
    async def public_addresses(hostname, port):
        return ["93.184.216.34"]

    class FakeWriter:
        def write(self, _data):
            pass

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

    async def connect(*args, **kwargs):
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 200 OK\r\ncf-mitigated: challenge\r\n\r\n")
        reader.feed_eof()
        return reader, FakeWriter()

    monkeypatch.setattr(resource_probe, "_public_addresses", public_addresses)
    monkeypatch.setattr(resource_probe.asyncio, "open_connection", connect)
    with pytest.raises(ProbeFailure, match="site_challenge"):
        asyncio.run(resource_probe.check_url_available("http://example.com/"))


def test_browser_check_title_is_not_saved_as_article_title(monkeypatch):
    async def public_addresses(hostname, port):
        return ["93.184.216.34"]

    class FakeWriter:
        def write(self, _data):
            pass

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

    async def connect(*args, **kwargs):
        reader = asyncio.StreamReader()
        reader.feed_data(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n"
            b"<title>A quick browser check, then you\xe2\x80\x99re on your way.</title>"
        )
        reader.feed_eof()
        return reader, FakeWriter()

    monkeypatch.setattr(resource_probe, "_public_addresses", public_addresses)
    monkeypatch.setattr(resource_probe.asyncio, "open_connection", connect)
    with pytest.raises(ProbeFailure, match="site_challenge"):
        asyncio.run(resource_probe.check_url_available("http://example.com/"))


def test_probe_rejects_private_dns_answers(monkeypatch):
    async def getaddrinfo(*args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        ]

    loop = asyncio.new_event_loop()
    monkeypatch.setattr(loop, "getaddrinfo", getaddrinfo)
    try:
        with pytest.raises(ProbeFailure, match="blocked_address"):
            loop.run_until_complete(_public_addresses("attacker.example", 443))
    finally:
        loop.close()


def test_probe_reports_certificate_verification_failure(monkeypatch):
    import ssl

    async def public_addresses(hostname, port):
        return ["93.184.216.34"]

    async def connect(*args, **kwargs):
        raise ssl.SSLCertVerificationError("certificate verification failed")

    monkeypatch.setattr(resource_probe, "_public_addresses", public_addresses)
    monkeypatch.setattr(resource_probe.asyncio, "open_connection", connect)
    with pytest.raises(ProbeFailure, match="certificate_error"):
        asyncio.run(resource_probe.check_url_available("https://example.com/"))


@pytest.mark.parametrize("address", ["224.0.0.1", "ff02::1", "::ffff:8.8.8.8"])
def test_probe_rejects_multicast_and_mapped_addresses(address):
    with pytest.raises(ProbeFailure, match="blocked_address"):
        asyncio.run(_public_addresses(address, 443))


def test_probe_revalidates_redirect_destination_before_connecting(monkeypatch):
    resolved = []
    connections = []
    original_public_addresses = resource_probe._public_addresses

    async def public_addresses(hostname, port):
        resolved.append(hostname)
        if hostname == "example.com":
            return ["93.184.216.34"]
        return await original_public_addresses(hostname, port)

    class FakeWriter:
        def write(self, _data):
            pass

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

    async def open_connection(address, port, **_kwargs):
        connections.append((address, port))
        reader = asyncio.StreamReader()
        reader.feed_data(
            b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/private\r\n"
            b"Content-Length: 0\r\n\r\n"
        )
        reader.feed_eof()
        return reader, FakeWriter()

    monkeypatch.setattr(resource_probe, "_public_addresses", public_addresses)
    monkeypatch.setattr(resource_probe.asyncio, "open_connection", open_connection)

    with pytest.raises(ProbeFailure, match="blocked_address"):
        asyncio.run(resource_probe.check_url_available("http://example.com/"))

    assert resolved == ["example.com", "127.0.0.1"]
    assert connections == [("93.184.216.34", 80)]
