"""Owner-scoped, idempotent knowledge run lifecycle and atomic publication."""

import asyncio
import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from podflow.core.config import get_settings
from podflow.knowledge.generation import GenerationLimitExceeded, generate_artifact_content
from podflow.knowledge.provider import GroqProvider, ProviderFailure
from podflow.knowledge.validation import InvalidGeneratedArtifact, SourceSnapshot
from podflow.persistence.db.models.knowledge import (
    ArtifactVersion,
    ArtifactVersionSource,
    KnowledgeArtifact,
    ProcessingRun,
    ProcessingRunResource,
    Resource,
    ResourceVersion,
)
from podflow.persistence.db.session import owner_transaction


def _run_lease() -> timedelta:
    return timedelta(seconds=max(60, get_settings().knowledge_generation_timeout_seconds + 10))


class KnowledgeRunError(ValueError):
    def __init__(self, code: str, status_code: int = 422):
        self.code = code
        self.status_code = status_code
        super().__init__(code)


@dataclass(frozen=True)
class RunReservation:
    run_id: uuid.UUID
    status: str
    started: bool
    attempt: int
    artifact_id: uuid.UUID | None = None
    artifact_version_id: uuid.UUID | None = None
    failure_code: str | None = None


def _fingerprint(resource_ids: list[uuid.UUID]) -> str:
    canonical = json.dumps(sorted(str(value) for value in resource_ids), separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _attempt(run: ProcessingRun) -> int:
    value = run.model_metadata.get("attempt", 1)
    return value if isinstance(value, int) and value > 0 else 1


async def _now(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.clock_timestamp()))).scalar_one()


async def _artifact_for_run(db: AsyncSession, owner_id: uuid.UUID, run_id: uuid.UUID):
    return (
        await db.execute(
            select(KnowledgeArtifact.id, ArtifactVersion.id)
            .join(ArtifactVersion, ArtifactVersion.artifact_id == KnowledgeArtifact.id)
            .where(
                KnowledgeArtifact.owner_id == owner_id,
                ArtifactVersion.originating_run_id == run_id,
            )
        )
    ).one_or_none()


async def _existing_reservation(
    db: AsyncSession,
    owner_id: uuid.UUID,
    idempotency_key: str,
    fingerprint: str,
    *,
    for_update: bool,
) -> RunReservation | None:
    statement = select(ProcessingRun).where(
        ProcessingRun.owner_id == owner_id,
        ProcessingRun.knowledge_request_key == idempotency_key,
    )
    if for_update:
        statement = statement.with_for_update()
    run = (await db.execute(statement)).scalar_one_or_none()
    if run is None:
        return None
    if run.request_fingerprint != fingerprint:
        raise KnowledgeRunError("idempotency_key_reused", 409)
    if run.status == "succeeded":
        artifact = await _artifact_for_run(db, owner_id, run.id)
        if artifact is None:
            raise KnowledgeRunError("completed_run_missing_artifact", 500)
        return RunReservation(run.id, run.status, False, _attempt(run), artifact[0], artifact[1])
    now = await _now(db)
    if run.status == "running" and run.lease_expires_at and run.lease_expires_at > now:
        return RunReservation(run.id, run.status, False, _attempt(run))

    next_attempt = _attempt(run) + 1
    model_metadata = dict(run.model_metadata)
    model_metadata["attempt"] = next_attempt
    run.model_metadata = model_metadata
    run.status = "running"
    run.started_at = now
    run.finished_at = None
    run.lease_expires_at = now + _run_lease()
    run.failure_code = None
    run.failure_detail = None
    await db.flush()
    return RunReservation(run.id, "running", True, next_attempt)


async def _owned_sources(
    db: AsyncSession, owner_id: uuid.UUID, resource_ids: list[uuid.UUID]
) -> list[tuple[Resource, ResourceVersion]]:
    resources = list((await db.execute(
        select(Resource)
        .where(Resource.owner_id == owner_id, Resource.id.in_(resource_ids))
        .order_by(Resource.id)
        .with_for_update()
    )).scalars())
    if len(resources) != len(resource_ids):
        raise KnowledgeRunError("source_not_found", 404)

    versions = list((await db.execute(
        select(ResourceVersion)
        .where(ResourceVersion.resource_id.in_(resource_ids))
        .order_by(ResourceVersion.version_number.desc())
    )).scalars())
    latest: dict[uuid.UUID, ResourceVersion] = {}
    for version in versions:
        latest.setdefault(version.resource_id, version)
    if any(
        resource.id not in latest or not latest[resource.id].extracted_text
        for resource in resources
    ):
        raise KnowledgeRunError("source_not_extracted")
    by_id = {resource.id: resource for resource in resources}
    return [(by_id[resource_id], latest[resource_id]) for resource_id in resource_ids]


async def _read_pinned_sources(
    db: AsyncSession, owner_id: uuid.UUID, run_id: uuid.UUID
) -> list[SourceSnapshot]:
    records = (await db.execute(
        select(Resource, ResourceVersion)
        .join(ProcessingRunResource, ProcessingRunResource.resource_id == Resource.id)
        .join(ResourceVersion, ResourceVersion.id == ProcessingRunResource.resource_version_id)
        .join(ProcessingRun, ProcessingRun.id == ProcessingRunResource.run_id)
        .where(ProcessingRun.id == run_id, ProcessingRun.owner_id == owner_id,
               Resource.owner_id == owner_id)
        .order_by(Resource.id)
    )).all()
    if not records:
        raise KnowledgeRunError("source_version_not_found", 404)
    from podflow.knowledge.generation import snapshots_from_versions

    try:
        return snapshots_from_versions(list(records))
    except GenerationLimitExceeded as exc:
        raise KnowledgeRunError(exc.code, 413) from None


async def _reserve_new_run(
    db: AsyncSession,
    owner_id: uuid.UUID,
    idempotency_key: str,
    fingerprint: str,
    resource_ids: list[uuid.UUID],
) -> RunReservation:
    existing = await _existing_reservation(
        db, owner_id, idempotency_key, fingerprint, for_update=True
    )
    if existing is not None:
        return existing

    sources = await _owned_sources(db, owner_id, resource_ids)
    from podflow.knowledge.generation import snapshots_from_versions

    try:
        snapshots_from_versions(sources)
    except GenerationLimitExceeded as exc:
        raise KnowledgeRunError(exc.code, 413) from None

    settings = get_settings()
    if settings.groq_api_key is None:
        raise KnowledgeRunError("provider_not_configured", 503)
    now = await _now(db)
    run_id = uuid.uuid4()
    insert_result = await db.execute(
        pg_insert(ProcessingRun)
        .values(
            id=run_id,
            owner_id=owner_id,
            status="running",
            started_at=now,
            lease_expires_at=now + _run_lease(),
            model_metadata={
                "provider": "groq",
                "model": settings.knowledge_model_id,
                "schema_version": "1.0",
                "attempt": 1,
            },
            knowledge_request_key=idempotency_key,
            request_fingerprint=fingerprint,
        )
        .on_conflict_do_nothing(
            index_elements=["owner_id", "knowledge_request_key"],
            index_where=ProcessingRun.knowledge_request_key.is_not(None),
        )
        .returning(ProcessingRun.id)
    )
    inserted_id = insert_result.scalar_one_or_none()
    if inserted_id is None:
        await db.flush()
        existing = await _existing_reservation(
            db, owner_id, idempotency_key, fingerprint, for_update=True
        )
        if existing is None:
            raise KnowledgeRunError("run_reservation_failed", 503)
        return existing

    db.add_all([
        ProcessingRunResource(
            run_id=run_id,
            resource_version_id=version.id,
            resource_id=resource.id,
        )
        for resource, version in sources
    ])
    await db.flush()
    return RunReservation(run_id, "running", True, 1)


async def reserve_knowledge_run(
    owner_id: uuid.UUID, idempotency_key: str, resource_ids: list[uuid.UUID]
) -> RunReservation:
    fingerprint = _fingerprint(resource_ids)
    try:
        async with owner_transaction(owner_id) as db:
            return await _reserve_new_run(
                db, owner_id, idempotency_key, fingerprint, resource_ids
            )
    except IntegrityError:
        # A concurrent insert with this owner/key won the unique-index race.
        async with owner_transaction(owner_id) as db:
            existing = await _existing_reservation(
                db, owner_id, idempotency_key, fingerprint, for_update=True
            )
            if existing is None:
                raise KnowledgeRunError("run_reservation_failed", 503) from None
            return existing


async def _publish(
    owner_id: uuid.UUID,
    run_id: uuid.UUID,
    attempt: int,
    sources: list[SourceSnapshot],
    content: dict[str, Any],
) -> RunReservation:
    async with owner_transaction(owner_id) as db:
        run = (await db.execute(
            select(ProcessingRun).where(
                ProcessingRun.id == run_id,
                ProcessingRun.owner_id == owner_id,
            ).with_for_update()
        )).scalar_one_or_none()
        if run is None:
            raise KnowledgeRunError("run_not_found", 404)
        if run.status == "succeeded":
            artifact = await _artifact_for_run(db, owner_id, run.id)
            if artifact is None:
                raise KnowledgeRunError("completed_run_missing_artifact", 500)
            return RunReservation(run.id, run.status, False, attempt, artifact[0], artifact[1])
        if run.status != "running" or _attempt(run) != attempt:
            raise KnowledgeRunError("run_attempt_expired", 409)

        artifact = KnowledgeArtifact(owner_id=owner_id, title=content["title"])
        db.add(artifact)
        await db.flush()
        version = ArtifactVersion(
            artifact_id=artifact.id,
            version_number=1,
            originating_run_id=run.id,
            content=content,
        )
        db.add(version)
        await db.flush()
        db.add_all([
            ArtifactVersionSource(
                artifact_version_id=version.id,
                resource_version_id=source.resource_version_id,
                resource_id=source.resource_id,
            )
            for source in sources
        ])
        now = await _now(db)
        run.status = "succeeded"
        run.finished_at = now
        run.lease_expires_at = None
        run.failure_code = None
        run.failure_detail = None
        await db.flush()
        return RunReservation(run.id, "succeeded", False, attempt, artifact.id, version.id)


async def _mark_failed(owner_id: uuid.UUID, run_id: uuid.UUID, attempt: int, code: str) -> None:
    async with owner_transaction(owner_id) as db:
        run = (await db.execute(
            select(ProcessingRun).where(
                ProcessingRun.id == run_id,
                ProcessingRun.owner_id == owner_id,
            ).with_for_update()
        )).scalar_one_or_none()
        if run is None or run.status != "running" or _attempt(run) != attempt:
            return
        run.status = "failed"
        run.finished_at = await _now(db)
        run.lease_expires_at = None
        run.failure_code = code
        run.failure_detail = None
        await db.flush()


async def execute_knowledge_run(owner_id: uuid.UUID, reservation: RunReservation) -> RunReservation:
    """Generate from pinned inputs and publish all success records atomically."""
    if not reservation.started:
        return reservation
    try:
        async with owner_transaction(owner_id) as db:
            sources = await _read_pinned_sources(db, owner_id, reservation.run_id)
        settings = get_settings()
        if settings.groq_api_key is None:
            raise KnowledgeRunError("provider_not_configured", 503)
        provider = GroqProvider(
            settings.groq_api_key,
            settings.knowledge_model_id,
            timeout_seconds=settings.knowledge_generation_timeout_seconds - 5,
        )
        content_model = await asyncio.wait_for(
            generate_artifact_content(sources, provider),
            timeout=settings.knowledge_generation_timeout_seconds,
        )
        content = content_model.model_dump(mode="json")
        return await _publish(
            owner_id, reservation.run_id, reservation.attempt, sources, content
        )
    except KnowledgeRunError:
        await _mark_failed(owner_id, reservation.run_id, reservation.attempt, "run_failed")
        raise
    except GenerationLimitExceeded as exc:
        code = exc.code
    except ProviderFailure as exc:
        code = exc.code
    except InvalidGeneratedArtifact:
        code = "invalid_model_output"
    except TimeoutError:
        code = "generation_timeout"
    except Exception:
        # Provider/body/database internals can contain sensitive values; persist only a safe code.
        code = "generation_failed"
    await _mark_failed(owner_id, reservation.run_id, reservation.attempt, code)
    return RunReservation(
        reservation.run_id,
        "failed",
        False,
        reservation.attempt,
        failure_code=code,
    )


async def get_knowledge_run(owner_id: uuid.UUID, run_id: uuid.UUID) -> RunReservation:
    async with owner_transaction(owner_id) as db:
        run = (await db.execute(
            select(ProcessingRun).where(
                ProcessingRun.id == run_id,
                ProcessingRun.owner_id == owner_id,
                ProcessingRun.knowledge_request_key.is_not(None),
            )
        )).scalar_one_or_none()
        if run is None:
            raise KnowledgeRunError("run_not_found", 404)
        artifact = (
            await _artifact_for_run(db, owner_id, run.id)
            if run.status == "succeeded"
            else None
        )
        return RunReservation(
            run.id,
            run.status,
            False,
            _attempt(run),
            artifact[0] if artifact else None,
            artifact[1] if artifact else None,
            run.failure_code,
        )
