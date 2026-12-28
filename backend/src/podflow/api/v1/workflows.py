import asyncio
import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from podflow.api.dependencies.auth import get_current_user, get_verified_subject
from podflow.chat.turns import accept_question, process_chat_turn, retry_question
from podflow.core.event_log import event, failure, step, url_fields
from podflow.knowledge.document import build_document, document_snapshot
from podflow.persistence.db.models.knowledge import (
    ArtifactVersion,
    ChatMessage,
    Conversation,
    ConversationArtifact,
    KnowledgeArtifact,
    MessageArtifactVersion,
    MessageCitation,
    Presentation,
    PresentationShare,
    Resource,
)
from podflow.persistence.db.models.user import UserProfile
from podflow.persistence.db.session import get_db, owner_transaction
from podflow.schemas.database import (
    ArtifactCreate,
    ArtifactRead,
    ArtifactVersionCreate,
    ArtifactVersionRead,
    ChatCitationRead,
    ChatMessageCreate,
    ChatMessageRead,
    ChatTurnRead,
    ConversationAttachmentsUpdate,
    ConversationCreate,
    ConversationRead,
    ConversationTitleUpdate,
    PresentationCreate,
    PresentationRead,
    PresentationShareIssued,
    ProfileRead,
    PublicPresentationRead,
    ResourceBatchCreate,
    ResourceBatchItem,
    ResourceBatchRead,
    ResourceCreate,
    ResourceRead,
)
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent
from podflow.security.presentation_shares import generate_share_token
from podflow.security.resource_probe import ProbeFailure, check_url_available
from podflow.security.title_search import search_indexed_title
from podflow.security.upload_storage import storage_request, validate_upload
from podflow.storage.operations import (
    complete_deletion,
    finalize_upload,
    prepare_deletion,
    reserve_upload,
)

router = APIRouter(prefix="/api/v1", tags=["workflows"])
private_router = APIRouter(dependencies=[Depends(get_current_user)])
_URL_SHAPE = re.compile(r"https?://[^/?#\s]+(?:[/?#][^\s]*)?\Z", re.IGNORECASE)
_MAX_RESOURCE_LINES = 25
_PROBE_CONCURRENCY = 5


def _normalize_resource_url(value: str) -> str:
    candidate = value.strip()
    if (
        len(candidate) > 2048
        or not _URL_SHAPE.fullmatch(candidate)
        or any(ord(char) < 32 or char.isspace() for char in candidate)
    ):
        raise ValueError("invalid_url")
    try:
        parts = urlsplit(candidate)
        hostname = parts.hostname
        port = parts.port
        if (
            not hostname
            or parts.username
            or parts.password
            or parts.scheme.lower() not in {"http", "https"}
        ):
            raise ValueError("invalid_url")
        hostname = hostname.rstrip(".").encode("idna").decode("ascii").lower()
        default_port = 443 if parts.scheme.lower() == "https" else 80
        if port not in {None, default_port}:
            raise ValueError("invalid_port")
        hostpart = f"[{hostname}]" if ":" in hostname else hostname
        netloc = hostpart if port in {None, default_port} else f"{hostpart}:{port}"
        return urlunsplit((parts.scheme.lower(), netloc, parts.path or "/", parts.query, ""))
    except (UnicodeError, ValueError) as exc:
        if str(exc) in {"invalid_url", "invalid_port"}:
            raise
        raise ValueError("invalid_url") from exc


async def _resource_for_url(db: AsyncSession, owner_id: uuid.UUID, url: str) -> Resource | None:
    result = await db.execute(
        select(Resource).where(
            Resource.owner_id == owner_id,
            Resource.kind == "url",
            Resource.submitted_url == url,
        )
    )
    return result.scalar_one_or_none()


async def _insert_url_resource(
    db: AsyncSession, owner_id: uuid.UUID, url: str, title: str | None = None
) -> tuple[Resource, bool]:
    statement = (
        pg_insert(Resource)
        .values(owner_id=owner_id, kind="url", submitted_url=url, title=title, metadata_json={})
        .on_conflict_do_nothing(
            index_elements=[Resource.owner_id, Resource.submitted_url],
            index_where=Resource.kind == "url",
        )
        .returning(Resource.id)
    )
    inserted = (await db.execute(statement)).scalar_one_or_none()
    resource = await _resource_for_url(db, owner_id, url)
    if resource is None:
        raise HTTPException(500, "Resource registration failed")
    return resource, inserted is not None


@private_router.get("/auth/me", response_model=ProfileRead)
async def profile_me(user: UserProfile = Depends(get_current_user)) -> ProfileRead:
    event("auth.profile.requested")
    return ProfileRead.model_validate(user)


@private_router.post("/resources", response_model=ResourceRead, status_code=201)
async def create_resource(
    body: ResourceCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Resource:
    if body.kind == "upload":
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "File storage is not configured")
    try:
        url = _normalize_resource_url(str(body.submitted_url))
    except ValueError as exc:
        raise HTTPException(422, "Invalid URL") from exc
    existing = await _resource_for_url(db, user.auth_user_id, url)
    if existing:
        event("resource.url.reused", resource_id=existing.id, **url_fields(url))
        return existing
    try:
        title = await check_url_available(url)
    except ProbeFailure as exc:
        if exc.code != "site_challenge":
            raise HTTPException(422, f"URL unavailable: {exc.code}") from exc
        title = await search_indexed_title(url)
    resource, created = await _insert_url_resource(db, user.auth_user_id, url, title)
    event("resource.url.prepared", resource_id=resource.id, created=created,
          title_found=title is not None, **url_fields(url))
    return resource


@private_router.post("/resources/batch", response_model=ResourceBatchRead)
async def create_resources_batch(
    body: ResourceBatchCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ResourceBatchRead:
    if len(body.text.encode("utf-8")) > 65_536:
        raise HTTPException(422, "Batch text exceeds 64 KiB")
    lines = [
        (number, value.strip())
        for number, value in enumerate(body.text.splitlines(), 1)
        if value.strip()
    ]
    if not lines or len(lines) > _MAX_RESOURCE_LINES:
        raise HTTPException(422, "Provide between 1 and 25 nonblank URL lines")

    event("resource.batch.started", line_count=len(lines))
    normalized: dict[int, str] = {}
    outcomes: dict[int, ResourceBatchItem] = {}
    first_line_by_url: dict[str, int] = {}
    for line_number, value in lines:
        try:
            url = _normalize_resource_url(value)
        except ValueError as exc:
            outcomes[line_number] = ResourceBatchItem(
                line_number=line_number, status="invalid", error_code=str(exc)
            )
            continue
        if url in first_line_by_url:
            outcomes[line_number] = ResourceBatchItem(
                line_number=line_number,
                submitted_url=url,
                status="duplicate_in_batch",
                duplicate_of_line=first_line_by_url[url],
            )
            continue
        normalized[line_number] = url
        first_line_by_url[url] = line_number

    urls = list(normalized.values())
    existing_result = await db.execute(
        select(Resource).where(
            Resource.owner_id == user.auth_user_id,
            Resource.kind == "url",
            Resource.submitted_url.in_(urls),
        )
    ) if urls else None
    existing_by_url = {
        resource.submitted_url: resource for resource in existing_result.scalars()
    } if existing_result else {}
    semaphore = asyncio.Semaphore(_PROBE_CONCURRENCY)

    candidates: list[tuple[int, str]] = []
    for line_number, url in normalized.items():
        existing = existing_by_url.get(url)
        if existing:
            outcomes[line_number] = ResourceBatchItem(
                line_number=line_number,
                submitted_url=url,
                status="already_exists",
                resource=ResourceRead.model_validate(existing),
            )
        else:
            candidates.append((line_number, url))

    probe_results: dict[int, str | None] = {}
    titles: dict[int, str | None] = {}
    unverified: set[int] = set()

    async def probe(line_number: int, url: str) -> None:
        async with semaphore:
            try:
                titles[line_number] = await check_url_available(url)
            except ProbeFailure as exc:
                if exc.code == "site_challenge":
                    unverified.add(line_number)
                    titles[line_number] = await search_indexed_title(url)
                    probe_results[line_number] = None
                else:
                    probe_results[line_number] = exc.code
            else:
                probe_results[line_number] = None

    await asyncio.gather(*(probe(number, url) for number, url in candidates))
    for line_number, url in candidates:
        error_code = probe_results[line_number]
        if error_code:
            outcomes[line_number] = ResourceBatchItem(
                line_number=line_number,
                submitted_url=url,
                status="unavailable",
                error_code=error_code,
            )
            continue
        resource, created = await _insert_url_resource(
            db, user.auth_user_id, url, titles[line_number]
        )
        outcomes[line_number] = ResourceBatchItem(
            line_number=line_number,
            submitted_url=url,
            status="created" if created else "already_exists",
            resource=ResourceRead.model_validate(resource),
            error_code="availability_unverified" if line_number in unverified else None,
        )
    for line_number, outcome in tuple(outcomes.items()):
        if outcome.status == "duplicate_in_batch":
            first = outcomes.get(outcome.duplicate_of_line or -1)
            if first and first.resource:
                outcomes[line_number] = outcome.model_copy(update={"resource": first.resource})
    counts: dict[str, int] = {}
    for number, outcome in outcomes.items():
        counts[outcome.status] = counts.get(outcome.status, 0) + 1
        event("resource.batch.item", level=logging.DEBUG, line=number, outcome=outcome.status,
              failure_code=outcome.error_code,
              resource_id=outcome.resource.id if outcome.resource else None)
    event("resource.batch.prepared", counts=counts)
    return ResourceBatchRead(results=[outcomes[number] for number, _ in lines])


@router.post("/resources/upload", response_model=ResourceRead, status_code=201)
async def upload_resource(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
    owner_id: uuid.UUID = Depends(get_verified_subject),
) -> ResourceRead:
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(413, "File exceeds the 10 MB limit")
    with step("resource.upload.validate", bytes_received=len(data)) as fields:
        content_type = validate_upload(filename, bytes(data))
        fields["content_type"] = content_type
    digest = hashlib.sha256(data).hexdigest()
    async with owner_transaction(owner_id) as db:
        operation = await reserve_upload(db, owner_id, digest, len(data))
        operation_id, path = operation.id, operation.storage_path
    event("resource.upload.reserved", operation_id=operation_id, bytes_received=len(data),
          content_type=content_type)
    token = request.headers.get("authorization", "")
    try:
        await storage_request("POST", path, token, bytes(data), content_type)
    except HTTPException as upload_error:
        event(
            "resource.upload.verify_after_error", level=logging.WARNING,
            operation_id=operation_id, status_code=upload_error.status_code,
        )
        try:
            stored = await storage_request("GET", path, token)
        except HTTPException:
            raise upload_error from None
        if (
            stored is None
            or hashlib.sha256(stored).hexdigest() != digest
            or len(stored) != len(data)
        ):
            raise upload_error from None
    async with owner_transaction(owner_id) as db:
        resource = await finalize_upload(db, owner_id, operation_id, digest, filename)
        output = ResourceRead.model_validate(resource)
    event("resource.upload.saved", resource_id=output.id, operation_id=operation_id)
    return output


@router.delete("/resources/{resource_id}", status_code=204)
async def delete_resource(
    resource_id: uuid.UUID,
    request: Request,
    owner_id: uuid.UUID = Depends(get_verified_subject),
) -> None:
    async with owner_transaction(owner_id) as db:
        operation = await prepare_deletion(db, owner_id, resource_id)
        operation_id = operation.id if operation else None
        path = operation.storage_path if operation and operation.status == "pending" else None
    if path is None:
        event("resource.delete.record_removed", resource_id=resource_id)
        return
    try:
        await storage_request("DELETE", path, request.headers.get("authorization", ""))
    except HTTPException as exc:
        failure("resource.delete.storage_pending", exc, resource_id=resource_id,
                operation_id=operation_id, status_code=exc.status_code)
        return
    async with owner_transaction(owner_id) as db:
        await complete_deletion(db, owner_id, operation_id)
    event("resource.delete.completed", resource_id=resource_id, operation_id=operation_id)


@private_router.get("/resources", response_model=list[ResourceRead])
async def list_resources(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Resource]:
    result = await db.execute(
        select(Resource)
        .where(Resource.owner_id == user.auth_user_id)
        .order_by(Resource.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result.scalars())


@private_router.get("/resources/{resource_id}", response_model=ResourceRead)
async def get_resource(
    resource_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Resource:
    result = await db.execute(
        select(Resource).where(Resource.id == resource_id, Resource.owner_id == user.auth_user_id)
    )
    return _not_found(result.scalar_one_or_none(), "Resource")


@private_router.post("/resources/{resource_id}/refresh-title", response_model=ResourceRead)
async def refresh_resource_title(
    resource_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Resource:
    result = await db.execute(
        select(Resource).where(Resource.id == resource_id, Resource.owner_id == user.auth_user_id)
    )
    resource = _not_found(result.scalar_one_or_none(), "Resource")
    if resource.kind != "url" or not resource.submitted_url:
        raise HTTPException(422, "This resource does not have a URL")
    try:
        url = _normalize_resource_url(resource.submitted_url)
        title = await check_url_available(url)
    except ValueError as exc:
        raise HTTPException(422, "Invalid URL") from exc
    except ProbeFailure as exc:
        if exc.code != "site_challenge":
            raise HTTPException(422, "Unable to retrieve title") from exc
        title = await search_indexed_title(url)
    if not title:
        return resource
    updated = await db.execute(
        update(Resource)
        .where(Resource.id == resource_id, Resource.owner_id == user.auth_user_id)
        .values(title=title)
        .returning(Resource)
    )
    return _not_found(updated.scalar_one_or_none(), "Resource")


@private_router.get("/artifacts", response_model=list[ArtifactRead])
async def list_artifacts(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ArtifactRead]:
    latest_versions = select(
        ArtifactVersion,
        func.row_number()
        .over(
            partition_by=ArtifactVersion.artifact_id,
            order_by=(ArtifactVersion.version_number.desc(), ArtifactVersion.created_at.desc()),
        )
        .label("version_rank"),
    ).subquery()
    latest_version = aliased(ArtifactVersion, latest_versions)
    result = await db.execute(
        select(KnowledgeArtifact, latest_version)
        .outerjoin(
            latest_versions,
            (latest_versions.c.artifact_id == KnowledgeArtifact.id)
            & (latest_versions.c.version_rank == 1),
        )
        .where(KnowledgeArtifact.owner_id == user.auth_user_id)
        .order_by(KnowledgeArtifact.updated_at.desc(), KnowledgeArtifact.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        ArtifactRead(
            id=artifact.id,
            title=artifact.title,
            lifecycle_status=artifact.lifecycle_status,
            latest_version=ArtifactVersionRead.model_validate(version)
            if version is not None and version.id is not None
            else None,
        )
        for artifact, version in result.all()
    ]


@private_router.get("/artifacts/{artifact_id}", response_model=ArtifactRead)
async def get_artifact(
    artifact_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArtifactRead:
    result = await db.execute(
        select(KnowledgeArtifact).where(
            KnowledgeArtifact.id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
    )
    artifact = _not_found(result.scalar_one_or_none(), "Artifact")
    version_result = await db.execute(
        select(ArtifactVersion)
        .where(ArtifactVersion.artifact_id == artifact.id)
        .order_by(ArtifactVersion.version_number.desc())
        .limit(1)
    )
    version = version_result.scalar_one_or_none()
    return ArtifactRead(
        id=artifact.id,
        title=artifact.title,
        lifecycle_status=artifact.lifecycle_status,
        latest_version=ArtifactVersionRead.model_validate(version) if version else None,
    )


@private_router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact(
    artifact_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(
        delete(KnowledgeArtifact).where(
            KnowledgeArtifact.id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        ).returning(KnowledgeArtifact.id)
    )
    _not_found(result.scalar_one_or_none(), "Artifact")


@private_router.post("/artifacts", response_model=ArtifactRead, status_code=201)
async def create_artifact(
    body: ArtifactCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArtifactRead:
    artifact = KnowledgeArtifact(owner_id=user.auth_user_id, title=body.title)
    db.add(artifact)
    await db.flush()
    version = ArtifactVersion(artifact_id=artifact.id, version_number=1, content=body.content)
    db.add(version)
    await db.flush()
    return ArtifactRead(
        id=artifact.id,
        title=artifact.title,
        lifecycle_status=artifact.lifecycle_status,
        latest_version=ArtifactVersionRead.model_validate(version),
    )


@private_router.post(
    "/artifacts/{artifact_id}/versions", response_model=ArtifactVersionRead, status_code=201
)
async def create_artifact_version(
    artifact_id: uuid.UUID,
    body: ArtifactVersionCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArtifactVersion:
    result = await db.execute(
        select(KnowledgeArtifact)
        .where(
            KnowledgeArtifact.id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
        .with_for_update()
    )
    artifact = _not_found(result.scalar_one_or_none(), "Artifact")
    latest = await db.execute(
        select(ArtifactVersion.version_number)
        .where(ArtifactVersion.artifact_id == artifact.id)
        .order_by(ArtifactVersion.version_number.desc())
        .limit(1)
    )
    next_number = (latest.scalar_one_or_none() or 0) + 1
    if body.version_number != next_number:
        raise HTTPException(409, f"Next version_number must be {next_number}")
    if body.originating_run_id is not None:
        raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "Processing runs are not available")
    version = ArtifactVersion(
        artifact_id=artifact.id,
        version_number=next_number,
        content=body.content,
    )
    db.add(version)
    await db.flush()
    return version


@private_router.get("/artifacts/{artifact_id}/versions", response_model=list[ArtifactVersionRead])
async def list_artifact_versions(
    artifact_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ArtifactVersion]:
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(
            ArtifactVersion.artifact_id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
        .order_by(ArtifactVersion.version_number.desc())
    )
    versions = list(result.scalars())
    if not versions:
        raise HTTPException(404, "Artifact not found")
    return versions


@private_router.get(
    "/artifacts/{artifact_id}/versions/{version_id}", response_model=ArtifactVersionRead
)
async def get_artifact_version(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ArtifactVersion:
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(
            ArtifactVersion.id == version_id,
            ArtifactVersion.artifact_id == artifact_id,
            KnowledgeArtifact.owner_id == user.auth_user_id,
        )
    )
    return _not_found(result.scalar_one_or_none(), "Artifact version")


@private_router.post("/conversations", response_model=ConversationRead, status_code=201)
async def create_conversation(
    body: ConversationCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationRead:
    conversation = Conversation(owner_id=user.auth_user_id, title=body.title)
    db.add(conversation)
    await db.flush()
    if body.artifact_version_ids:
        versions = await db.execute(
            select(ArtifactVersion.id)
            .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
            .where(
                ArtifactVersion.id.in_(body.artifact_version_ids),
                KnowledgeArtifact.owner_id == user.auth_user_id,
            )
        )
        owned_ids = set(versions.scalars())
        if owned_ids != set(body.artifact_version_ids):
            raise HTTPException(404, "One or more artifact versions were not found")
        db.add_all(
            ConversationArtifact(conversation_id=conversation.id, artifact_version_id=version_id)
            for version_id in owned_ids
        )
    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        artifact_version_ids=body.artifact_version_ids,
        messages=[],
    )


@private_router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationRead]:
    result = await db.execute(
        select(Conversation)
        .where(Conversation.owner_id == user.auth_user_id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    conversations = list(result.scalars())
    output = []
    for conversation in conversations:
        attachment_result = await db.execute(
            select(ConversationArtifact.artifact_version_id).where(
                ConversationArtifact.conversation_id == conversation.id
            )
        )
        output.append(
            ConversationRead(
                id=conversation.id,
                title=conversation.title,
                artifact_version_ids=list(attachment_result.scalars()),
                messages=[],
            )
        )
    return output


@private_router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(
        delete(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == user.auth_user_id,
        ).returning(Conversation.id)
    )
    _not_found(result.scalar_one_or_none(), "Conversation")


@private_router.put("/conversations/{conversation_id}/title", response_model=ConversationRead)
async def rename_conversation(
    conversation_id: uuid.UUID,
    body: ConversationTitleUpdate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationRead:
    conversation = await _owned_conversation(db, conversation_id, user.auth_user_id)
    conversation.title = body.title
    await db.flush()
    return await get_conversation(conversation_id, user, db)


@private_router.post(
    "/conversations/{conversation_id}/messages", response_model=ChatTurnRead
)
async def create_user_message(
    conversation_id: uuid.UUID,
    body: ChatMessageCreate,
    user: UserProfile = Depends(get_current_user),
) -> ChatTurnRead:
    accepted = await accept_question(
        user.auth_user_id, conversation_id, body.request_id, body.content
    )
    event("chat.question.accepted", conversation_id=conversation_id,
          message_id=accepted.message_id, status=accepted.status)
    if accepted.status == "pending":
        await process_chat_turn(user.auth_user_id, conversation_id, accepted.message_id)
    return await _chat_turn_read(user.auth_user_id, conversation_id, accepted.message_id)


@private_router.post(
    "/conversations/{conversation_id}/messages/{message_id}/retry",
    response_model=ChatTurnRead,
)
async def retry_chat_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
) -> ChatTurnRead:
    accepted = await retry_question(user.auth_user_id, conversation_id, message_id)
    event("chat.question.retry", conversation_id=conversation_id,
          message_id=accepted.message_id, status=accepted.status)
    if accepted.status == "pending":
        await process_chat_turn(user.auth_user_id, conversation_id, accepted.message_id)
    return await _chat_turn_read(user.auth_user_id, conversation_id, accepted.message_id)


@private_router.get("/conversations/{conversation_id}", response_model=ConversationRead)
async def get_conversation(
    conversation_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationRead:
    conversation = await _owned_conversation(db, conversation_id, user.auth_user_id)
    attachment_result = await db.execute(
        select(ConversationArtifact.artifact_version_id).where(
            ConversationArtifact.conversation_id == conversation.id
        )
    )
    message_result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at)
    )
    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        artifact_version_ids=list(attachment_result.scalars()),
        messages=[
            await _chat_message_read(db, message) for message in message_result.scalars()
        ],
    )


async def _chat_message_read(db: AsyncSession, message: ChatMessage) -> ChatMessageRead:
    scope = list(
        (
            await db.scalars(
                select(MessageArtifactVersion.artifact_version_id).where(
                    MessageArtifactVersion.message_id == message.id
                )
            )
        ).all()
    )
    citations = list(
        (
            await db.scalars(
                select(MessageCitation)
                .where(MessageCitation.message_id == message.id)
                .order_by(MessageCitation.citation_order)
            )
        ).all()
    )
    return ChatMessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        created_at=message.created_at,
        status=message.status,
        failure_code=message.failure_code,
        retrieval_mode=message.retrieval_mode,
        attempt=message.attempt,
        artifact_version_ids=scope,
        citations=[
            ChatCitationRead(
                citation_order=item.citation_order,
                artifact_version_id=item.artifact_version_id,
                artifact_title=item.artifact_title,
                source_version_id=item.resource_version_id,
                source_title=item.source_title,
                excerpt=item.quote,
                locator=item.locator,
                evidence_id=item.evidence_id,
            )
            for item in citations
        ],
    )


async def _chat_turn_read(
    owner_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
) -> ChatTurnRead:
    async with owner_transaction(owner_id) as db:
        question = await db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.role == "user",
            )
        )
        if question is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
        answer = await db.scalar(
            select(ChatMessage).where(ChatMessage.parent_message_id == question.id)
        )
        return ChatTurnRead(
            question=await _chat_message_read(db, question),
            answer=await _chat_message_read(db, answer) if answer else None,
        )


@private_router.put("/conversations/{conversation_id}/attachments", response_model=ConversationRead)
async def replace_conversation_attachments(
    conversation_id: uuid.UUID,
    body: ConversationAttachmentsUpdate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationRead:
    conversation = await _owned_conversation(
        db, conversation_id, user.auth_user_id, lock_for_update=True
    )
    ids = set(body.artifact_version_ids)
    if len(ids) != len(body.artifact_version_ids):
        raise HTTPException(422, "Artifact version IDs must be unique")
    versions = (
        await db.execute(
            select(ArtifactVersion.id)
            .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
            .where(ArtifactVersion.id.in_(ids), KnowledgeArtifact.owner_id == user.auth_user_id)
        )
        if ids
        else None
    )
    if versions is not None and set(versions.scalars()) != ids:
        raise HTTPException(404, "One or more artifact versions were not found")
    await db.execute(
        delete(ConversationArtifact).where(ConversationArtifact.conversation_id == conversation.id)
    )
    db.add_all(
        ConversationArtifact(conversation_id=conversation.id, artifact_version_id=version_id)
        for version_id in ids
    )
    await db.flush()
    event("chat.attachments.prepared", conversation_id=conversation.id,
          artifact_version_ids=body.artifact_version_ids)
    return await get_conversation(conversation.id, user, db)


@private_router.post("/presentations", response_model=PresentationRead, status_code=201)
async def create_presentation(
    body: PresentationCreate,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Presentation:
    version = await _owned_version(db, body.artifact_version_id, user.auth_user_id)
    presentation = Presentation(
        owner_id=user.auth_user_id,
        artifact_version_id=version.id,
        snapshot=body.snapshot,
    )
    db.add(presentation)
    await db.flush()
    return presentation


@private_router.post(
    "/artifacts/{artifact_id}/versions/{version_id}/document-share", status_code=201
)
async def create_document_share(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    response: Response,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(ArtifactVersion.id == version_id, ArtifactVersion.artifact_id == artifact_id,
               KnowledgeArtifact.owner_id == user.auth_user_id)
    )
    version = _not_found(result.scalar_one_or_none(), "Artifact version")
    try:
        content = KnowledgeArtifactContent.model_validate(version.content)
    except ValidationError:
        raise HTTPException(409, "Artifact version cannot be shared") from None
    presentation = Presentation(
        owner_id=user.auth_user_id,
        artifact_version_id=version_id,
        snapshot=document_snapshot(build_document(content, str(version_id))),
    )
    db.add(presentation)
    await db.flush()
    generated = generate_share_token()
    expires_at = datetime.now(UTC) + timedelta(hours=24)
    share = PresentationShare(presentation_id=presentation.id, token_hash=generated.token_hash,
                              expires_at=expires_at)
    db.add(share)
    await db.flush()
    response.headers["Cache-Control"] = "private, no-store"
    return {"presentation_id": presentation.id, "share_id": share.id,
            "token": generated.bearer_token, "expires_at": expires_at}


@private_router.get("/artifacts/{artifact_id}/versions/{version_id}/document-shares")
async def list_document_shares(
    artifact_id: uuid.UUID,
    version_id: uuid.UUID,
    response: Response,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PresentationShare, Presentation)
        .join(Presentation, Presentation.id == PresentationShare.presentation_id)
        .join(ArtifactVersion, ArtifactVersion.id == Presentation.artifact_version_id)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(KnowledgeArtifact.id == artifact_id, ArtifactVersion.id == version_id,
               KnowledgeArtifact.owner_id == user.auth_user_id,
               Presentation.owner_id == user.auth_user_id,
               PresentationShare.revoked_at.is_(None),
               PresentationShare.expires_at > func.now())
        .order_by(PresentationShare.created_at.desc())
    )
    response.headers["Cache-Control"] = "private, no-store"
    return [{"presentation_id": presentation.id, "share_id": share.id,
             "expires_at": share.expires_at} for share, presentation in result.all()]


@private_router.post(
    "/presentations/{presentation_id}/shares",
    response_model=PresentationShareIssued,
    status_code=201,
)
async def create_share(
    presentation_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PresentationShareIssued:
    result = await db.execute(
        select(Presentation).where(
            Presentation.id == presentation_id, Presentation.owner_id == user.auth_user_id
        )
    )
    presentation = _not_found(result.scalar_one_or_none(), "Presentation")
    generated = generate_share_token()
    expires_at = datetime.now(UTC) + timedelta(hours=24)
    share = PresentationShare(
        presentation_id=presentation.id,
        token_hash=generated.token_hash,
        expires_at=expires_at,
    )
    db.add(share)
    await db.flush()
    return PresentationShareIssued(id=share.id, token=generated.bearer_token, expires_at=expires_at)


@private_router.get("/presentations/{presentation_id}", response_model=PresentationRead)
async def get_presentation(
    presentation_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Presentation:
    result = await db.execute(
        select(Presentation).where(
            Presentation.id == presentation_id, Presentation.owner_id == user.auth_user_id
        )
    )
    return _not_found(result.scalar_one_or_none(), "Presentation")


@private_router.delete("/presentations/{presentation_id}/shares/{share_id}", status_code=204)
async def revoke_share(
    presentation_id: uuid.UUID,
    share_id: uuid.UUID,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(
        select(PresentationShare)
        .join(Presentation, Presentation.id == PresentationShare.presentation_id)
        .where(
            PresentationShare.id == share_id,
            Presentation.id == presentation_id,
            Presentation.owner_id == user.auth_user_id,
        )
    )
    share = _not_found(result.scalar_one_or_none(), "Share")
    share.revoked_at = datetime.now(UTC)


@router.get("/shares/{token}", response_model=PublicPresentationRead)
async def resolve_share(
    token: str,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> PublicPresentationRead:
    response.headers.update(
        {
            "Cache-Control": "private, no-store, no-cache, max-age=0, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
            "Surrogate-Control": "no-store",
        }
    )
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    result = await db.execute(select(func.resolve_presentation_share(token_hash)))
    snapshot = result.scalar_one_or_none()
    if snapshot is None:
        raise HTTPException(
            404,
            "Share not found or expired",
            headers={
                "Cache-Control": "private, no-store, no-cache, max-age=0, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "Surrogate-Control": "no-store",
            },
        )
    return PublicPresentationRead(snapshot=snapshot)


router.include_router(private_router)


async def _owned_version(
    db: AsyncSession, version_id: uuid.UUID, owner_id: uuid.UUID
) -> ArtifactVersion:
    result = await db.execute(
        select(ArtifactVersion)
        .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
        .where(ArtifactVersion.id == version_id, KnowledgeArtifact.owner_id == owner_id)
    )
    return _not_found(result.scalar_one_or_none(), "Artifact version")


async def _owned_conversation(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    owner_id: uuid.UUID,
    *,
    lock_for_update: bool = False,
) -> Conversation:
    query = select(Conversation).where(
        Conversation.id == conversation_id, Conversation.owner_id == owner_id
    )
    if lock_for_update:
        query = query.with_for_update()
    result = await db.execute(query)
    return _not_found(result.scalar_one_or_none(), "Conversation")


def _not_found(value, resource: str):
    if value is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{resource} not found")
    return value
