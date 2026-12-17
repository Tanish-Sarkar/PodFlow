import asyncio

import pytest

from podflow.security import html_fetch


class Writer:
    def __init__(self):
        self.request = b""

    def write(self, data):
        self.request += data

    async def drain(self):
        pass

    def close(self):
        pass

    async def wait_closed(self):
        pass


def install_responses(monkeypatch, responses):
    requests = []

    async def addresses(host, port):
        if host == "127.0.0.1":
            raise html_fetch.ProbeFailure("blocked_address")
        return ["93.184.216.34"]

    async def connect(address, port, **kwargs):
        reader = asyncio.StreamReader()
        reader.feed_data(responses.pop(0))
        reader.feed_eof()
        writer = Writer()
        requests.append((address, port, kwargs, writer))
        return reader, writer

    monkeypatch.setattr(html_fetch, "_public_addresses", addresses)
    monkeypatch.setattr(html_fetch.asyncio, "open_connection", connect)
    return requests


def test_fetches_complete_html_using_pinned_address(monkeypatch):
    requests = install_responses(monkeypatch, [
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 5\r\n\r\nhello"
    ])
    result = asyncio.run(html_fetch.fetch_html("https://example.com/a?q=1"))
    assert result.body == b"hello"
    assert requests[0][0] == "93.184.216.34"
    assert requests[0][2]["server_hostname"] == "example.com"
    assert b"GET /a?q=1 HTTP/1.1" in requests[0][3].request
    assert b"Authorization" not in requests[0][3].request


@pytest.mark.parametrize(("response", "code"), [
    (b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\n\r\n", "unsupported_content_type"),
    (b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n", "access_denied"),
    (b"HTTP/1.1 200 OK\r\ncf-mitigated: challenge\r\n\r\n", "browser_verification_required"),
    (
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 4\r\n\r\na",
        "invalid_response",
    ),
    (b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 3000000\r\n\r\n", "too_large"),
])
def test_rejects_invalid_responses(monkeypatch, response, code):
    install_responses(monkeypatch, [response])
    with pytest.raises(html_fetch.FetchFailure, match=code):
        asyncio.run(html_fetch.fetch_html("http://example.com/"))


def test_redirect_revalidates_destination(monkeypatch):
    requests = install_responses(monkeypatch, [
        b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/\r\nContent-Length: 0\r\n\r\n"
    ])
    with pytest.raises(html_fetch.FetchFailure, match="blocked_address"):
        asyncio.run(html_fetch.fetch_html("http://example.com/"))
    assert len(requests) == 1


def test_rejects_https_downgrade(monkeypatch):
    install_responses(monkeypatch, [
        b"HTTP/1.1 302 Found\r\nLocation: http://example.com/\r\nContent-Length: 0\r\n\r\n"
    ])
    with pytest.raises(html_fetch.FetchFailure, match="insecure_redirect"):
        asyncio.run(html_fetch.fetch_html("https://example.com/"))


def test_chunked_body_and_streaming_limit(monkeypatch):
    install_responses(monkeypatch, [
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n"
        b"Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n"
    ])
    monkeypatch.setattr(html_fetch, "MAX_HTML_BYTES", 4)
    with pytest.raises(html_fetch.FetchFailure, match="too_large"):
        asyncio.run(html_fetch.fetch_html("http://example.com/"))


def test_timeout_is_reported(monkeypatch):
    async def stalled(_url):
        raise TimeoutError

    monkeypatch.setattr(html_fetch, "_request", stalled)
    with pytest.raises(html_fetch.FetchFailure, match="timeout"):
        asyncio.run(html_fetch.fetch_html("http://example.com/"))


@pytest.mark.parametrize("url", [
    "https://youtube.com/watch?v=abc", "https://drive.google.com/file/1",
    "https://example.com/a\r\nHost:evil", "http://user:pass@example.com/",
])
def test_unsupported_and_invalid_targets(url):
    with pytest.raises(html_fetch.FetchFailure):
        asyncio.run(html_fetch.fetch_html(url))
