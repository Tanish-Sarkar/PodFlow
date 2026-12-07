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
