"""Owner-scoped public HTML extraction endpoints."""

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select, text

from podflow.api.dependencies.auth import get_verified_subject
from podflow.core.event_log import event, failure
from podflow.extraction.challenge import is_browser_verification_text
from podflow.extraction.orchestration import execute_extraction
from podflow.extraction.service import ExtractionError, start_extraction
from podflow.persistence.db.models.knowledge import ProcessingRun, Resource, ResourceVersion
from podflow.persistence.db.session import async_session_maker, set_rls_user

router = APIRouter(prefix="/api/v1/resources", tags=["extraction"])
NO_STORE = {"Cache-Control": "private, no-store"}


class ExtractionRequest(BaseModel):
    expected_run_id: uuid.UUID | None = None


@asynccontextmanager
async def _transaction(owner_id: uuid.UUID):
    async with async_session_maker() as db:
        async with db.begin():
            await db.execute(text("SELECT set_config('role', 'podflow_runtime', true)"))
            await set_rls_user(db, owner_id)
            yield db


async def _status(db, owner_id: uuid.UUID, resource_id: uuid.UUID):
    resource = (await db.execute(
        select(Resource).where(Resource.id == resource_id, Resource.owner_id == owner_id)
    )).scalar_one_or_none()
    if resource is None:
        raise HTTPException(404, "Resource not found")
    run = (await db.execute(
        select(ProcessingRun)
        .where(
            ProcessingRun.owner_id == owner_id,
            ProcessingRun.extraction_resource_id == resource_id,
        )
        .order_by(ProcessingRun.created_at.desc(), ProcessingRun.id.desc())
        .limit(1)
    )).scalar_one_or_none()
    latest = (await db.execute(
        select(ResourceVersion)
        .where(ResourceVersion.resource_id == resource_id)
        .order_by(ResourceVersion.version_number.desc())
        .limit(1)
    )).scalar_one_or_none()
    state = run.status if run else "not_started"
    failure_code = run.failure_code if run else None
    if run and state in {"running", "queued"} and (
        run.lease_expires_at is None or run.lease_expires_at <= datetime.now(UTC)
    ):
        state = "interrupted"
    if (
        latest and resource.kind == "url"
        and is_browser_verification_text(latest.extracted_text or "")
    ):
        latest = None
        if state in {"succeeded", "not_started"}:
            state = "failed"
            failure_code = "browser_verification_required"
    return {
        "status": state,
        "run_id": str(run.id) if run else None,
        "failure_code": failure_code,
        "version_id": str(latest.id) if latest else None,
    }


@router.get("/{resource_id}/extraction")
async def extraction_status(
    resource_id: uuid.UUID, response: Response, owner_id: uuid.UUID = Depends(get_verified_subject)
):
    response.headers.update(NO_STORE)
    async with _transaction(owner_id) as db:
        return await _status(db, owner_id, resource_id)


@router.post("/{resource_id}/extraction")
async def extract_resource(
    resource_id: uuid.UUID, body: ExtractionRequest, response: Response, request: Request,
    owner_id: uuid.UUID = Depends(get_verified_subject),
):
    response.headers.update(NO_STORE)
    try:
        async with _transaction(owner_id) as db:
            attempt = await start_extraction(db, owner_id, resource_id, body.expected_run_id)
            run_id = attempt.run.id
            started = attempt.started
            submitted_url = attempt.submitted_url
            storage_path = attempt.storage_path
            source_name = attempt.source_name
            source_hash = attempt.source_hash
    except ExtractionError as exc:
        status_code = 404 if exc.code == "resource_not_found" else 422
        failure("extraction.reservation.rejected", exc, resource_id=resource_id,
                failure_code=exc.code, status_code=status_code)
        raise HTTPException(status_code, exc.code, headers=NO_STORE) from exc
    event("extraction.run.reserved", resource_id=resource_id, run_id=run_id, started=started)
    if started:
        if storage_path is None:
            await execute_extraction(owner_id, resource_id, run_id, submitted_url)
        else:
            await execute_extraction(
                owner_id, resource_id, run_id, None, storage_path=storage_path,
                source_name=source_name, source_hash=source_hash,
                authorization=request.headers.get("authorization", ""),
            )
    async with _transaction(owner_id) as db:
        result = await _status(db, owner_id, resource_id)
    if result["status"] in {"queued", "running"}:
        response.status_code = 202
    event("extraction.run.status", resource_id=resource_id, **result)
    return result


@router.get("/{resource_id}/versions/{version_id}")
async def resource_version(
    resource_id: uuid.UUID, version_id: uuid.UUID, response: Response,
    owner_id: uuid.UUID = Depends(get_verified_subject),
):
    response.headers.update(NO_STORE)
    async with _transaction(owner_id) as db:
        version = (await db.execute(
            select(ResourceVersion)
            .join(Resource, Resource.id == ResourceVersion.resource_id)
            .where(Resource.id == resource_id, Resource.owner_id == owner_id,
                   ResourceVersion.id == version_id)
        )).scalar_one_or_none()
        if version is None:
            raise HTTPException(404, "Resource version not found", headers=NO_STORE)
        return {
            "id": str(version.id), "text": version.extracted_text,
            "fetched_at": version.fetched_at, "metadata": version.source_metadata,
        }
