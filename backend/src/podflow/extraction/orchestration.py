"""Execute a committed extraction attempt without holding a database connection."""

import asyncio
import hashlib
import uuid
from datetime import UTC, datetime
from importlib.metadata import version

from fastapi import HTTPException
from sqlalchemy import text

from podflow.core.event_log import event, failure, step
from podflow.extraction.docx_parser import extract_docx
from podflow.extraction.html_parser import extract_html_text, hugging_face_space_embed
from podflow.extraction.pdf_parser import extract_pdf
from podflow.extraction.service import (
    MAX_TEXT_BYTES,
    ExtractionError,
    complete_extraction,
    fail_extraction,
)
from podflow.persistence.db.session import async_session_maker, set_rls_user
from podflow.security.html_fetch import FetchedHtml, FetchFailure, fetch_html
from podflow.security.upload_storage import storage_request

_parser_slots = asyncio.Semaphore(2)
# Near-limit HTML took over four seconds on the Windows deployment target.
_parse_timeout = 10


async def _parse(body: bytes, url: str) -> str | None:
    return await _run_parser(extract_html_text, body, url)


async def fetch_source_html(url: str) -> FetchedHtml:
    page = await fetch_html(url)
    embed_url = hugging_face_space_embed(page.body, page.final_url)
    if embed_url:
        return await fetch_html(embed_url)
    return page


async def _run_parser(parser, *args):
    await _parser_slots.acquire()
    task = asyncio.create_task(asyncio.to_thread(parser, *args))

    def release_slot(completed):
        _parser_slots.release()
        if not completed.cancelled():
            completed.exception()

    task.add_done_callback(release_slot)
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=_parse_timeout)
    except (TimeoutError, ExtractionError):
        raise
    except Exception as exc:
        raise ExtractionError("parser_failed") from exc


def _bounded_text(value: str) -> tuple[str, bool]:
    encoded = value.encode("utf-8")
    if len(encoded) <= MAX_TEXT_BYTES:
        return value, False
    prefix = encoded[:MAX_TEXT_BYTES].decode("utf-8", errors="ignore")
    boundary = prefix.rfind("\n")
    if boundary <= 0:
        raise ExtractionError("text_too_large")
    return prefix[:boundary], True


def _text_locators(value: str) -> list[dict]:
    locators = []
    offset = 0
    for line in value.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if content:
            if len(locators) == 255:
                locators.append({
                    "kind": "text_block", "ordinal": 256, "start": offset, "end": len(value),
                })
                break
            locators.append({
                "kind": "text_block", "ordinal": len(locators) + 1,
                "start": offset, "end": offset + len(content),
            })
        offset += len(line)
    return locators


async def execute_extraction(
    owner_id: uuid.UUID, resource_id: uuid.UUID, run_id: uuid.UUID, submitted_url: str | None,
    *, storage_path: str | None = None, source_name: str | None = None,
    source_hash: str | None = None, authorization: str = "",
) -> None:
    """Fetch and parse, then persist success or a safe failure in a new transaction."""
    trace = {"run_id": run_id, "resource_id": resource_id}
    event("extraction.run.started", source_kind="upload" if storage_path else "web", **trace)
    try:
        if storage_path is not None:
            try:
                body = await storage_request("GET", storage_path, authorization)
            except HTTPException as exc:
                raise ExtractionError("storage_unavailable") from exc
            if body is None or hashlib.sha256(body).hexdigest() != source_hash:
                raise ExtractionError("source_hash_mismatch")
            event("extraction.upload.verified", source_bytes=len(body), **trace)
            if source_name and source_name.lower().endswith(".pdf"):
                with step("extraction.parse", parser="pypdf", **trace):
                    extracted, locators, textless_pages, truncated = await _run_parser(
                        extract_pdf, body
                    )
                metadata = {
                    "source_name": source_name,
                    "storage_path": storage_path,
                    "media_type": "application/pdf",
                    "parser": "pypdf",
                    "parser_version": version("pypdf"),
                    "truncated": truncated,
                    "offset_unit": "unicode_codepoints",
                    "locators": locators,
                    "textless_pages": textless_pages,
                }
            elif source_name and source_name.lower().endswith(".docx"):
                with step("extraction.parse", parser="python-docx", **trace):
                    extracted, locators, truncated = await _run_parser(extract_docx, body)
                metadata = {
                    "source_name": source_name,
                    "storage_path": storage_path,
                    "media_type": (
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    ),
                    "parser": "python-docx",
                    "parser_version": version("python-docx"),
                    "truncated": truncated,
                    "offset_unit": "unicode_codepoints",
                    "locators": locators,
                }
            else:
                try:
                    extracted = body.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ExtractionError("invalid_utf8") from exc
                extracted, truncated = _bounded_text(extracted)
                metadata = {
                    "source_name": source_name,
                    "storage_path": storage_path,
                    "media_type": "text/markdown",
                    "parser": "utf-8",
                    "parser_version": "1",
                    "truncated": truncated,
                    "locators": [{"kind": "lines", "start": 1, "end": len(extracted.splitlines())}],
                }
        else:
            if submitted_url is None:
                raise ExtractionError("unsupported_source")
            page = await fetch_source_html(submitted_url)
            body = page.body
            with step("extraction.parse", parser="trafilatura", **trace):
                extracted = await _parse(body, page.final_url)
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
                "offset_unit": "unicode_codepoints",
                "locators": _text_locators(extracted),
            }
        fetched_at = datetime.now(UTC)
        event("extraction.parsed", parser=metadata["parser"], text_chars=len(extracted),
              locator_count=len(metadata["locators"]), truncated=metadata["truncated"], **trace)
        with step("extraction.persist", **trace):
            async with async_session_maker() as db:
                async with db.begin():
                    await db.execute(text("SELECT set_config('role', 'podflow_runtime', true)"))
                    await set_rls_user(db, owner_id)
                    await complete_extraction(
                        db, owner_id, resource_id, run_id, extracted, metadata,
                        hashlib.sha256(body).hexdigest(), fetched_at,
                    )
    except (FetchFailure, ExtractionError, TimeoutError) as exc:
        code = "parser_timeout" if isinstance(exc, TimeoutError) else exc.code
        failure("extraction.run.failed", exc, failure_code=code, **trace)
        if code in {"attempt_expired", "resource_not_found"}:
            return
        async with async_session_maker() as db:
            async with db.begin():
                await db.execute(text("SELECT set_config('role', 'podflow_runtime', true)"))
                await set_rls_user(db, owner_id)
                try:
                    await fail_extraction(db, owner_id, resource_id, run_id, code)
                except ExtractionError as record_error:
                    if record_error.code not in {"attempt_expired", "resource_not_found"}:
                        raise
