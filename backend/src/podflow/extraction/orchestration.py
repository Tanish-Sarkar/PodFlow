"""Execute a committed extraction attempt without holding a database connection."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime
from importlib.metadata import version

from sqlalchemy import text

from podflow.extraction.html_parser import extract_html_text
from podflow.extraction.service import (
    MAX_TEXT_BYTES,
    ExtractionError,
    complete_extraction,
    fail_extraction,
)
from podflow.persistence.db.session import async_session_maker, set_rls_user
from podflow.security.html_fetch import FetchFailure, fetch_html

_parser_slots = asyncio.Semaphore(2)
_parse_timeout = 2


async def _parse(body: bytes, url: str) -> str | None:
    await _parser_slots.acquire()
    task = asyncio.create_task(asyncio.to_thread(extract_html_text, body, url))
    task.add_done_callback(lambda _: _parser_slots.release())
    return await asyncio.wait_for(asyncio.shield(task), timeout=_parse_timeout)


def _bounded_text(value: str) -> tuple[str, bool]:
    encoded = value.encode("utf-8")
    if len(encoded) <= MAX_TEXT_BYTES:
        return value, False
    prefix = encoded[:MAX_TEXT_BYTES].decode("utf-8", errors="ignore")
    boundary = prefix.rfind("\n")
    if boundary <= 0:
        raise ExtractionError("text_too_large")
    return prefix[:boundary], True


async def execute_extraction(
    owner_id: uuid.UUID, resource_id: uuid.UUID, run_id: uuid.UUID, submitted_url: str
) -> None:
    """Fetch and parse, then persist success or a safe failure in a new transaction."""
    try:
        page = await fetch_html(submitted_url)
        fetched_at = datetime.now(UTC)
        extracted = await _parse(page.body, page.final_url)
        if not extracted:
            raise ExtractionError("no_readable_text")
        extracted, truncated = _bounded_text(extracted)
        metadata = {
            "submitted_url": submitted_url,
            "final_url": page.final_url,
            "media_type": "text/html",
            "parser": "trafilatura",
            "parser_version": version("trafilatura"),
            "parser_options": {"include_comments": False},
            "truncated": truncated,
        }
        async with async_session_maker() as db:
            async with db.begin():
                await db.execute(text("SELECT set_config('role', 'podflow_runtime', true)"))
                await set_rls_user(db, owner_id)
                await complete_extraction(
                    db, owner_id, resource_id, run_id, extracted, metadata,
                    hashlib.sha256(page.body).hexdigest(), fetched_at,
                )
    except (FetchFailure, ExtractionError, TimeoutError) as exc:
        code = "parser_timeout" if isinstance(exc, TimeoutError) else exc.code
        if code in {"attempt_expired", "resource_not_found"}:
            return
        async with async_session_maker() as db:
            async with db.begin():
                await db.execute(text("SELECT set_config('role', 'podflow_runtime', true)"))
                await set_rls_user(db, owner_id)
                try:
                    await fail_extraction(db, owner_id, resource_id, run_id, code)
                except ExtractionError as failure:
                    if failure.code not in {"attempt_expired", "resource_not_found"}:
                        raise
