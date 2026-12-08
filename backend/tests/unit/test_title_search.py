import asyncio

from podflow.core.config import Settings
from podflow.security import title_search


def test_index_result_requires_exact_page_match_and_sanitizes_title():
    payload = {"results": [
        {"url": "https://example.com/other", "title": "Wrong page"},
        {"url": "https://example.com/article", "title": " An &amp; article  title "},
    ]}
    title = title_search._extract_title(payload, "https://example.com/article")
    assert title == "An & article title"
    assert title_search._extract_title(payload, "https://other.example/article") is None
    assert title_search._extract_title(payload, "https://example.com/article?secret=value") is None


def test_search_is_not_called_without_an_endpoint(monkeypatch):
    monkeypatch.setattr(title_search, "get_settings", lambda: Settings(searxng_url=None))
    def unexpected_lookup(*args):
        raise AssertionError("search should be disabled")

    monkeypatch.setattr(title_search, "_lookup_sync", unexpected_lookup)
    assert asyncio.run(title_search.search_indexed_title("https://example.com/article")) is None


def test_query_string_is_not_sent_to_search(monkeypatch):
    monkeypatch.setattr(
        title_search, "get_settings", lambda: Settings(searxng_url="http://localhost:8088")
    )
    result = asyncio.run(title_search.search_indexed_title("https://example.com/?token=value"))
    assert result is None


def test_lookup_reads_only_the_matching_search_result(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def geturl(self):
            return "http://localhost:8088/search"

        def read(self, limit):
            return b'{"results":[{"url":"https://example.com/a","title":"Article"}]}'

    class Opener:
        def open(self, request, timeout):
            assert timeout == 3
            assert request.get_method() == "POST"
            return Response()

    monkeypatch.setattr(title_search, "build_opener", lambda *args: Opener())
    result = title_search._lookup_sync("https://example.com/a", "http://localhost:8088", None, None)
    assert result == "Article"
