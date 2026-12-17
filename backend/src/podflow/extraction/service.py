"""Transactional lifecycle for one resource extraction attempt."""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.persistence.db.models.knowledge import (
    ProcessingRun,
    ProcessingRunResource,
    Resource,
    ResourceVersion,
)

LEASE_DURATION = timedelta(seconds=60)
MAX_TEXT_BYTES = 256 * 1024
MAX_METADATA_BYTES = 32 * 1024
MAX_VERSIONS = 10


class ExtractionError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class StartResult:
    run: ProcessingRun
    started: bool
    submitted_url: str | None
    storage_path: str | None = None
    source_name: str | None = None
    source_hash: str | None = None


async def _lock_resource(db: AsyncSession, owner_id: uuid.UUID, resource_id: uuid.UUID):
    result = await db.execute(
        select(Resource)
        .where(Resource.id == resource_id, Resource.owner_id == owner_id)
        .with_for_update()
    )
    resource = result.scalar_one_or_none()
    if resource is None:
        raise ExtractionError("resource_not_found")
    return resource


async def _now(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


async def start_extraction(
    db: AsyncSession,
    owner_id: uuid.UUID,
    resource_id: uuid.UUID,
    expected_run_id: uuid.UUID | None = None,
) -> StartResult:
    """Start or return an attempt; caller commits before executing external work."""
    resource = await _lock_resource(db, owner_id, resource_id)
    storage_path = None
    source_hash = None
    if resource.kind == "upload":
        if not resource.title or not resource.title.lower().endswith(
            (".md", ".markdown", ".docx", ".pdf")
        ):
            raise ExtractionError("unsupported_source")
        storage_path = resource.metadata_json.get("storage_path")
        source_hash = resource.metadata_json.get("sha256")
        if (
            not isinstance(storage_path, str)
            or not storage_path.startswith(f"{owner_id}/")
            or not isinstance(source_hash, str)
            or len(source_hash) != 64
            or any(char not in "0123456789abcdef" for char in source_hash)
        ):
            raise ExtractionError("invalid_storage_reference")
    elif resource.kind != "url" or not resource.submitted_url:
        raise ExtractionError("unsupported_source")
    latest = (
        await db.execute(
            select(ProcessingRun)
            .where(
                ProcessingRun.owner_id == owner_id,
                ProcessingRun.extraction_resource_id == resource_id,
            )
            .order_by(ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = await _now(db)
    if latest and latest.status in {"queued", "running"}:
        if latest.lease_expires_at is not None and latest.lease_expires_at > now:
            return StartResult(latest, False, None)
        latest.status = "failed"
        latest.failure_code = "interrupted"
        latest.finished_at = now
        await db.flush()
    if latest and expected_run_id != latest.id:
        return StartResult(latest, False, None)
    if not latest and expected_run_id is not None:
        raise ExtractionError("stale_attempt")
    run = ProcessingRun(
        id=uuid.uuid4(),
        owner_id=owner_id,
        extraction_resource_id=resource_id,
        status="running",
        started_at=now,
        lease_expires_at=now + LEASE_DURATION,
        model_metadata={},
    )
    db.add(run)
    await db.flush()
    return StartResult(run, True, resource.submitted_url, storage_path, resource.title, source_hash)


async def _active_run(
    db: AsyncSession, owner_id: uuid.UUID, resource_id: uuid.UUID, run_id: uuid.UUID
) -> tuple[ProcessingRun, datetime]:
    await _lock_resource(db, owner_id, resource_id)
    run = (
        await db.execute(
            select(ProcessingRun)
            .where(
                ProcessingRun.id == run_id,
                ProcessingRun.owner_id == owner_id,
                ProcessingRun.extraction_resource_id == resource_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = await _now(db)
    if (
        run is None
        or run.status != "running"
        or run.lease_expires_at is None
        or run.lease_expires_at <= now
    ):
        raise ExtractionError("attempt_expired")
    return run, now


async def fail_extraction(
    db: AsyncSession,
    owner_id: uuid.UUID,
    resource_id: uuid.UUID,
    run_id: uuid.UUID,
    failure_code: str,
) -> ProcessingRun:
    """Persist a safe failure code without replacing the last usable version."""
    if not failure_code or len(failure_code) > 100 or not failure_code.replace("_", "").isalnum():
        raise ValueError("Invalid failure code")
    run, now = await _active_run(db, owner_id, resource_id, run_id)
    run.status = "failed"
    run.failure_code = failure_code
    run.finished_at = now
    await db.flush()
    return run


async def complete_extraction(
    db: AsyncSession,
    owner_id: uuid.UUID,
    resource_id: uuid.UUID,
    run_id: uuid.UUID,
    text: str,
    metadata: dict,
    body_hash: str,
    fetched_at: datetime,
) -> ResourceVersion:
    """Commit a version and its run link atomically in the caller's transaction."""
    if not text.strip():
        raise ExtractionError("no_readable_text")
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise ExtractionError("text_too_large")
    if len(json.dumps(metadata, ensure_ascii=False).encode("utf-8")) > MAX_METADATA_BYTES:
        raise ExtractionError("metadata_too_large")
    if fetched_at.tzinfo is None:
        raise ValueError("fetched_at must be timezone-aware")
    if len(body_hash) != 64 or any(c not in "0123456789abcdef" for c in body_hash):
        raise ValueError("body_hash must be a SHA-256 hex digest")
    run, now = await _active_run(db, owner_id, resource_id, run_id)
    latest = (
        await db.execute(
            select(ResourceVersion)
            .where(ResourceVersion.resource_id == resource_id)
            .order_by(ResourceVersion.version_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if latest and latest.extracted_text == text and latest.source_metadata == metadata:
        version = latest
    else:
        version_number = latest.version_number + 1 if latest else 1
        if version_number > MAX_VERSIONS:
            raise ExtractionError("version_limit")
        version = ResourceVersion(
            id=uuid.uuid4(),
            resource_id=resource_id,
            version_number=version_number,
            content_hash=digest,
            fetched_at=fetched_at,
            extracted_text=text,
            source_metadata=metadata,
        )
        db.add(version)
        await db.flush()
    db.add(ProcessingRunResource(
        run_id=run.id, resource_version_id=version.id, resource_id=resource_id
    ))
    run.status = "succeeded"
    run.finished_at = now
    run.model_metadata = {"body_hash": body_hash, "fetched_at": fetched_at.isoformat()}
    await db.flush()
    return version
