"""Accept, claim, answer, and retry private conversation turns safely."""

import asyncio
import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from podflow.chat.answer import ChatAnswer, generate_chat_answer
from podflow.chat.embedding_cache import get_or_create_clip_embeddings
from podflow.chat.embeddings import EmbeddingFailure, GeminiEmbedder
from podflow.chat.evidence import EvidenceClip, project_artifact
from podflow.chat.retrieval import (
    DEFAULT_TOP_K,
    MAX_CLIPS,
    rank_clips,
    rank_lexical_clips,
)
from podflow.core.config import get_settings
from podflow.knowledge.provider import GroqProvider, ProviderFailure
from podflow.persistence.db.models.knowledge import (
    ArtifactVersion,
    ChatMessage,
    Conversation,
    ConversationArtifact,
    KnowledgeArtifact,
    MessageArtifactVersion,
    MessageCitation,
)
from podflow.persistence.db.session import owner_transaction
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent

MAX_EMBEDDING_SECONDS = 75
MAX_RETRIEVAL_SECONDS = MAX_EMBEDDING_SECONDS * 2
MAX_GENERATION_SECONDS = 75
TURN_LEASE = timedelta(seconds=MAX_RETRIEVAL_SECONDS + MAX_GENERATION_SECONDS + 30)
logger = logging.getLogger(__name__)


class ChatTurnError(HTTPException):
    def __init__(self, status_code: int, code: str):
        super().__init__(status_code=status_code, detail=code)
        self.code = code


@dataclass(frozen=True)
class AcceptedTurn:
    message_id: uuid.UUID
    status: str
    created: bool


@dataclass(frozen=True)
class TurnInput:
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    owner_id: uuid.UUID
    content: str
    artifact_version_ids: tuple[uuid.UUID, ...]
    artifact_contents: tuple[tuple[str, dict], ...]
    history: tuple[dict[str, str], ...]
    attempt: int


def _fingerprint(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


async def accept_question(
    owner_id: uuid.UUID,
    conversation_id: uuid.UUID,
    request_id: uuid.UUID,
    content: str,
) -> AcceptedTurn:
    """Serialize against attachment replacement, validate ownership, and pin exact scope."""
    fingerprint = _fingerprint(content)
    async with owner_transaction(owner_id) as db:
        conversation = await db.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id, Conversation.owner_id == owner_id)
            .with_for_update()
        )
        if conversation is None:
            raise ChatTurnError(404, "conversation_not_found")
        existing = await db.scalar(
            select(ChatMessage).where(
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.request_id == request_id,
            )
        )
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise ChatTurnError(409, "idempotency_conflict")
            return AcceptedTurn(existing.id, existing.status or "failed", False)

        attached = tuple(
            (await db.scalars(
                select(ConversationArtifact.artifact_version_id)
                .where(ConversationArtifact.conversation_id == conversation_id)
                .order_by(
                    ConversationArtifact.attached_at,
                    ConversationArtifact.artifact_version_id,
                )
            )).all()
        )
        if not attached:
            raise ChatTurnError(409, "empty_artifact_scope")
        owned = set(
            (await db.scalars(
                select(ArtifactVersion.id)
                .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
                .where(
                    ArtifactVersion.id.in_(attached),
                    KnowledgeArtifact.owner_id == owner_id,
                )
            )).all()
        )
        if owned != set(attached):
            raise ChatTurnError(404, "artifact_version_not_found")
        message = ChatMessage(
            conversation_id=conversation_id,
            role="user",
            content=content,
            request_id=request_id,
            request_fingerprint=fingerprint,
            status="pending",
            attempt=0,
        )
        db.add(message)
        await db.flush()
        db.add_all(
            MessageArtifactVersion(message_id=message.id, artifact_version_id=version_id)
            for version_id in attached
        )
        await db.flush()
        return AcceptedTurn(message.id, "pending", True)


async def retry_question(
    owner_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
) -> AcceptedTurn:
    async with owner_transaction(owner_id) as db:
        conversation = await db.scalar(
            select(Conversation)
            .where(Conversation.id == conversation_id, Conversation.owner_id == owner_id)
            .with_for_update()
        )
        if conversation is None:
            raise ChatTurnError(404, "conversation_not_found")
        message = await db.scalar(
            select(ChatMessage)
            .where(
                ChatMessage.id == message_id,
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.role == "user",
            )
            .with_for_update()
        )
        if message is None:
            raise ChatTurnError(404, "message_not_found")
        if message.status == "generating":
            started = message.generation_started_at
            if started and datetime.now(UTC) - started < TURN_LEASE:
                return AcceptedTurn(message.id, "generating", False)
        elif message.status == "answered":
            return AcceptedTurn(message.id, "answered", False)
        elif message.status not in {"pending", "failed"}:
            raise ChatTurnError(409, "turn_not_retryable")
        message.status = "pending"
        message.failure_code = None
        message.generation_started_at = None
        await db.flush()
        return AcceptedTurn(message.id, "pending", True)


async def _claim_turn(
    owner_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
) -> TurnInput | None:
    async with owner_transaction(owner_id) as db:
        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.owner_id == owner_id
            )
        )
        if conversation is None:
            return None
        message = await db.scalar(
            select(ChatMessage)
            .where(
                ChatMessage.id == message_id,
                ChatMessage.conversation_id == conversation_id,
                ChatMessage.role == "user",
                ChatMessage.status == "pending",
            )
            .with_for_update()
        )
        if message is None:
            return None
        message.status = "generating"
        message.attempt += 1
        attempt = message.attempt
        message.generation_started_at = datetime.now(UTC)
        await db.flush()
        scope = tuple(
            (await db.scalars(
                select(MessageArtifactVersion.artifact_version_id).where(
                    MessageArtifactVersion.message_id == message_id
                )
            )).all()
        )
        versions = list(
            (await db.scalars(
                select(ArtifactVersion)
                .join(KnowledgeArtifact, KnowledgeArtifact.id == ArtifactVersion.artifact_id)
                .where(
                    ArtifactVersion.id.in_(scope),
                    KnowledgeArtifact.owner_id == owner_id,
                )
            )).all()
        ) if scope else []
        version_by_id = {version.id: version for version in versions}
        if set(version_by_id) != set(scope):
            message.status = "failed"
            message.failure_code = "pinned_artifact_unavailable"
            message.generation_started_at = None
            await db.flush()
            return None
        artifact_contents = tuple(
            (str(version_id), version_by_id[version_id].content) for version_id in scope
        )

        previous = list(
            (await db.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conversation_id,
                    ChatMessage.role == "user",
                    ChatMessage.status == "answered",
                    ChatMessage.id != message_id,
                    ChatMessage.created_at < message.created_at,
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(6)
            )).all()
        )
        history: list[dict[str, str]] = []
        current_scope = set(scope)
        for question in reversed(previous):
            prior_scope = set(
                (await db.scalars(
                    select(MessageArtifactVersion.artifact_version_id).where(
                        MessageArtifactVersion.message_id == question.id
                    )
                )).all()
            )
            # A previous answer based on any now-detached version is excluded in full.
            if not prior_scope or not prior_scope.issubset(current_scope):
                continue
            assistant = await db.scalar(
                select(ChatMessage).where(ChatMessage.parent_message_id == question.id)
            )
            history.append({"role": "user", "content": question.content})
            if assistant:
                history.append({"role": "assistant", "content": assistant.content})
        return TurnInput(
            conversation_id,
            message_id,
            owner_id,
            message.content,
            scope,
            artifact_contents,
            tuple(history),
            attempt,
        )


async def _finish_success(
    turn: TurnInput, answer: ChatAnswer, retrieval_mode: str
) -> None:
    async with owner_transaction(turn.owner_id) as db:
        question = await db.scalar(
            select(ChatMessage)
            .where(ChatMessage.id == turn.message_id)
            .with_for_update()
        )
        if question is None or question.status != "generating" or question.attempt != turn.attempt:
            return
        assistant = ChatMessage(
            conversation_id=turn.conversation_id,
            role="assistant",
            content=answer.content,
            parent_message_id=turn.message_id,
            retrieval_mode=retrieval_mode,
        )
        db.add(assistant)
        await db.flush()
        db.add_all(
            MessageArtifactVersion(message_id=assistant.id, artifact_version_id=version_id)
            for version_id in turn.artifact_version_ids
        )
        db.add_all(
            MessageCitation(
                message_id=assistant.id,
                citation_order=citation.order,
                artifact_version_id=uuid.UUID(citation.artifact_version_id),
                artifact_title=citation.artifact_title,
                evidence_id=citation.evidence_id,
                resource_version_id=uuid.UUID(citation.source_version_id),
                source_title=citation.source_title,
                quote=citation.excerpt,
                locator={"items": list(citation.locators)},
            )
            for citation in answer.citations
        )
        question.status = "answered"
        question.failure_code = None
        question.generation_started_at = None
        await db.flush()


async def _finish_failure(turn: TurnInput, code: str) -> None:
    async with owner_transaction(turn.owner_id) as db:
        question = await db.scalar(
            select(ChatMessage)
            .where(ChatMessage.id == turn.message_id)
            .with_for_update()
        )
        if question is None or question.status != "generating" or question.attempt != turn.attempt:
            return
        question.status = "failed"
        question.failure_code = code[:100]
        question.generation_started_at = None
        await db.flush()


def _clips(turn: TurnInput) -> list[EvidenceClip]:
    clips = []
    for version_id, raw_content in turn.artifact_contents:
        content = KnowledgeArtifactContent.model_validate(raw_content)
        clips.extend(project_artifact(content, version_id))
    if len(clips) > MAX_CLIPS:
        raise ChatTurnError(413, "artifact_evidence_limit_exceeded")
    return clips


async def process_chat_turn(
    owner_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID
) -> None:
    turn = await _claim_turn(owner_id, conversation_id, message_id)
    if turn is None:
        return
    code = "generation_failed"
    try:
        settings = get_settings()
        if settings.groq_api_key is None:
            raise ProviderFailure("provider_not_configured")
        clips = _clips(turn)
        retrieval_mode = "hybrid"
        if clips:
            ranked = None
            if settings.gemini_api_key is not None:
                embedder = GeminiEmbedder(
                    settings.gemini_api_key,
                    model=settings.gemini_embedding_model_id,
                    dimensions=settings.gemini_embedding_dimensions,
                )
                try:
                    doc_vectors = await asyncio.wait_for(
                        get_or_create_clip_embeddings(
                            owner_id,
                            clips,
                            embedder,
                            model=settings.gemini_embedding_model_id,
                            dimensions=settings.gemini_embedding_dimensions,
                        ),
                        timeout=MAX_EMBEDDING_SECONDS,
                    )
                    query_vector = await asyncio.wait_for(
                        embedder.embed_query(turn.content), timeout=MAX_EMBEDDING_SECONDS
                    )
                    ranked = rank_clips(
                        turn.content, clips, query_vector, doc_vectors, top_k=DEFAULT_TOP_K
                    )
                except EmbeddingFailure as exc:
                    logger.info(
                        "Chat using keyword fallback after embedding failure (%s)", exc.code
                    )
                except TimeoutError:
                    logger.info("Chat using keyword fallback after embedding timeout")
            if ranked is None:
                retrieval_mode = "keyword_fallback"
                ranked = rank_lexical_clips(turn.content, clips, top_k=DEFAULT_TOP_K)
            evidence = [item.clip for item in ranked]
        else:
            evidence = []
        provider = GroqProvider(
            settings.groq_api_key,
            settings.knowledge_model_id,
            timeout_seconds=settings.knowledge_generation_timeout_seconds,
        )
        answer = await asyncio.wait_for(
            generate_chat_answer(turn.content, evidence, provider, list(turn.history)),
            timeout=MAX_GENERATION_SECONDS,
        )
        await _finish_success(turn, answer, retrieval_mode)
    except EmbeddingFailure as exc:
        code = exc.code
    except ProviderFailure as exc:
        code = exc.code
    except ChatTurnError as exc:
        code = exc.code
    except Exception as exc:
        from podflow.chat.answer import InvalidChatAnswer

        if isinstance(exc, InvalidChatAnswer):
            code = str(exc)
        elif isinstance(exc, TimeoutError):
            code = "generation_timeout"
        else:
            code = "generation_failed"
    if code != "generation_failed" or not await _is_answered(turn):
        await _finish_failure(turn, code)


async def _is_answered(turn: TurnInput) -> bool:
    async with owner_transaction(turn.owner_id) as db:
        message = await db.scalar(select(ChatMessage).where(ChatMessage.id == turn.message_id))
        return message is not None and message.status == "answered"


async def read_turn(owner_id: uuid.UUID, conversation_id: uuid.UUID, message_id: uuid.UUID):
    from podflow.persistence.db.models.knowledge import ChatMessage

    async with owner_transaction(owner_id) as db:
        conversation = await db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.owner_id == owner_id
            )
        )
        if conversation is None:
            raise ChatTurnError(404, "conversation_not_found")
        return await db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.conversation_id == conversation_id,
            )
        )
