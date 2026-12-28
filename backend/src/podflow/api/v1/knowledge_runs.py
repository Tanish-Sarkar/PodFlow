"""Authenticated owner-scoped knowledge artifact generation routes."""

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from podflow.api.dependencies.auth import get_verified_subject
from podflow.core.event_log import event, failure
from podflow.knowledge.runs import (
    KnowledgeRunError,
    execute_knowledge_run,
    get_knowledge_run,
    reserve_knowledge_run,
)
from podflow.schemas.knowledge_artifact import KnowledgeGenerationRequest, KnowledgeRunRead

router = APIRouter(prefix="/api/v1/knowledge/runs", tags=["knowledge"])
NO_STORE = {"Cache-Control": "private, no-store"}


def _response(reservation, response: Response) -> KnowledgeRunRead:
    if reservation.status == "running":
        response.status_code = 202
    return KnowledgeRunRead(
        run_id=reservation.run_id,
        status=reservation.status,
        failure_code=reservation.failure_code,
        artifact_id=reservation.artifact_id,
        artifact_version_id=reservation.artifact_version_id,
    )


@router.post("", response_model=KnowledgeRunRead)
async def create_knowledge_artifact(
    body: KnowledgeGenerationRequest,
    response: Response,
    idempotency_key: uuid.UUID = Header(alias="Idempotency-Key"),
    owner_id: uuid.UUID = Depends(get_verified_subject),
) -> KnowledgeRunRead:
    response.headers.update(NO_STORE)
    try:
        reservation = await reserve_knowledge_run(
            owner_id, str(idempotency_key), body.resource_ids
        )
        event(
            "knowledge.run.reserved", run_id=reservation.run_id, attempt=reservation.attempt,
            status=reservation.status, started=reservation.started, resource_ids=body.resource_ids,
        )
        if reservation.started:
            reservation = await execute_knowledge_run(owner_id, reservation)
        return _response(reservation, response)
    except KnowledgeRunError as exc:
        failure("knowledge.request.rejected", exc, failure_code=exc.code,
                status_code=exc.status_code)
        raise HTTPException(exc.status_code, exc.code, headers=NO_STORE) from None


@router.get("/{run_id}", response_model=KnowledgeRunRead)
async def knowledge_run_status(
    run_id: uuid.UUID,
    response: Response,
    owner_id: uuid.UUID = Depends(get_verified_subject),
) -> KnowledgeRunRead:
    response.headers.update(NO_STORE)
    try:
        return _response(await get_knowledge_run(owner_id, run_id), response)
    except KnowledgeRunError as exc:
        raise HTTPException(exc.status_code, exc.code, headers=NO_STORE) from None
