import asyncio
import hashlib
import html
import json
import uuid
from contextlib import asynccontextmanager

import pytest

from podflow.extraction import orchestration
from podflow.extraction.service import ExtractionError
from podflow.security.html_fetch import FetchedHtml


@pytest.mark.parametrize("valid", [True, False])
def test_hugging_face_extraction_follows_only_the_matching_space_embed(monkeypatch, valid):
    landing = "https://huggingface.co/spaces/Example/research-guide"
    embed = "https://example-research-guide.hf.space/"
    target = embed if valid else "https://other-research-guide.hf.space/"
    payload = html.escape(json.dumps({"space": {"iframe": {"embedSrc": target}}}), quote=True)
    sites = []

    async def fetch(url):
        sites.append(url)
        if url == landing:
            return FetchedHtml(landing, f'<div data-props="{payload}">Loading</div>'.encode())
        return FetchedHtml(embed, b"<article>Real guide</article>")

    monkeypatch.setattr(orchestration, "fetch_html", fetch)
    if valid:
        result = asyncio.run(orchestration.fetch_source_html(landing))
        assert result.final_url == embed
        assert result.body == b"<article>Real guide</article>"
        assert sites == [landing, embed]
    else:
        with pytest.raises(ExtractionError, match="space_embed_unavailable"):
            asyncio.run(orchestration.fetch_source_html(landing))
        assert sites == [landing]


def test_bounded_text_preserves_complete_lines(monkeypatch):
    monkeypatch.setattr(orchestration, "MAX_TEXT_BYTES", 12)
    assert orchestration._bounded_text("first\nsecond line") == ("first", True)
    assert orchestration._bounded_text("short") == ("short", False)


def test_bounded_text_rejects_a_single_oversized_line(monkeypatch):
    monkeypatch.setattr(orchestration, "MAX_TEXT_BYTES", 4)
    with pytest.raises(ExtractionError, match="text_too_large"):
        orchestration._bounded_text("long line")


def test_web_locators_point_into_persisted_text_and_remain_bounded():
    text = "Heading\nFirst paragraph\n" + "Other\n" * 300
    locators = orchestration._text_locators(text)
    assert text[locators[0]["start"]:locators[0]["end"]] == "Heading"
    assert text[locators[1]["start"]:locators[1]["end"]] == "First paragraph"
    assert len(locators) == 256
    assert locators[-1]["end"] == len(text)


def test_parser_slot_remains_occupied_until_thread_finishes(monkeypatch):
    async def check():
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_thread(*args):
            started.set()
            await release.wait()
            return "done"

        monkeypatch.setattr(orchestration.asyncio, "to_thread", slow_thread)
        monkeypatch.setattr(orchestration, "_parser_slots", asyncio.Semaphore(1))
        monkeypatch.setattr(orchestration, "_parse_timeout", 0.01)
        with pytest.raises(TimeoutError):
            await orchestration._parse(b"body", "https://example.com")
        assert started.is_set()
        assert orchestration._parser_slots.locked()
        release.set()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert not orchestration._parser_slots.locked()

    asyncio.run(check())


def test_unexpected_parser_exception_has_safe_failure_code():
    def broken(_body):
        raise ValueError("untrusted content")

    with pytest.raises(ExtractionError, match="parser_failed"):
        asyncio.run(orchestration._run_parser(broken, b"body"))


def test_web_challenge_records_failure_without_saving_version(monkeypatch):
    body = (b"<html><body><article><h1>A quick browser check, then you're on your way</h1>"
            b"<p>This is a measure against bots and malicious requests. Your browser is given "
            b"a calculation task. You are granted access to the website.</p>"
            b"</article></body></html>")
    failures = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        @asynccontextmanager
        async def begin(self):
            yield

        async def execute(self, statement):
            pass

    async def fetch(url):
        return FetchedHtml(url, body)

    async def set_user(*args):
        pass

    async def failed(_db, _owner, _resource, _run, code):
        failures.append(code)

    async def unexpected_save(*args):
        pytest.fail("browser check must not be saved")

    monkeypatch.setattr(orchestration, "fetch_source_html", fetch)
    monkeypatch.setattr(orchestration, "async_session_maker", Session)
    monkeypatch.setattr(orchestration, "set_rls_user", set_user)
    monkeypatch.setattr(orchestration, "fail_extraction", failed)
    monkeypatch.setattr(orchestration, "complete_extraction", unexpected_save)
    asyncio.run(orchestration.execute_extraction(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "https://example.test/article",
    ))
    assert failures == ["browser_verification_required"]


def test_markdown_source_is_preserved_with_line_provenance(monkeypatch):
    source = "# Heading\n\nCode: café\n"
    body = source.encode("utf-8")
    recorded = {}

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        @asynccontextmanager
        async def begin(self):
            yield

        async def execute(self, statement):
            pass

    async def read(method, path, authorization):
        assert method == "GET"
        assert authorization == "Bearer user-token"
        return body

    async def set_user(db, owner):
        pass

    async def complete(db, owner, resource, run, text, metadata, digest, fetched_at):
        recorded.update(text=text, metadata=metadata, digest=digest)

    monkeypatch.setattr(orchestration, "async_session_maker", Session)
    monkeypatch.setattr(orchestration, "storage_request", read)
    monkeypatch.setattr(orchestration, "set_rls_user", set_user)
    monkeypatch.setattr(orchestration, "complete_extraction", complete)
    asyncio.run(orchestration.execute_extraction(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), None,
        storage_path="owner/file", source_name="notes.md",
        source_hash=hashlib.sha256(body).hexdigest(), authorization="Bearer user-token",
    ))
    assert recorded["text"] == source
    assert recorded["metadata"]["locators"] == [{"kind": "lines", "start": 1, "end": 3}]
    assert recorded["digest"] == hashlib.sha256(body).hexdigest()


@pytest.mark.parametrize(
    ("body", "expected_hash", "code"),
    [(b"wrong", "a" * 64, "source_hash_mismatch"),
     (b"\xff", hashlib.sha256(b"\xff").hexdigest(), "invalid_utf8")],
)
def test_invalid_markdown_records_failure(monkeypatch, body, expected_hash, code):
    recorded = []

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        @asynccontextmanager
        async def begin(self):
            yield

        async def execute(self, statement):
            pass

    async def read(*args):
        return body

    async def set_user(db, owner):
        pass

    async def fail(db, owner, resource, run, failure_code):
        recorded.append(failure_code)

    monkeypatch.setattr(orchestration, "async_session_maker", Session)
    monkeypatch.setattr(orchestration, "storage_request", read)
    monkeypatch.setattr(orchestration, "set_rls_user", set_user)
    monkeypatch.setattr(orchestration, "fail_extraction", fail)
    asyncio.run(orchestration.execute_extraction(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), None,
        storage_path="owner/file", source_name="notes.md", source_hash=expected_hash,
    ))
    assert recorded == [code]
