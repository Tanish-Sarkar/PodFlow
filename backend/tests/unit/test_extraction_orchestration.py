import asyncio

import pytest

from podflow.extraction import orchestration
from podflow.extraction.service import ExtractionError


def test_bounded_text_preserves_complete_lines(monkeypatch):
    monkeypatch.setattr(orchestration, "MAX_TEXT_BYTES", 12)
    assert orchestration._bounded_text("first\nsecond line") == ("first", True)
    assert orchestration._bounded_text("short") == ("short", False)


def test_bounded_text_rejects_a_single_oversized_line(monkeypatch):
    monkeypatch.setattr(orchestration, "MAX_TEXT_BYTES", 4)
    with pytest.raises(ExtractionError, match="text_too_large"):
        orchestration._bounded_text("long line")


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
