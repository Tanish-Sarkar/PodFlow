"""Persist vectors for immutable, owner-scoped artifact evidence clips."""

import hashlib
import logging
import math
import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from podflow.chat.embeddings import MAX_BATCH_SIZE
from podflow.chat.evidence import EvidenceClip
from podflow.chat.retrieval import Embedder
from podflow.core.event_log import event, failure, step
from podflow.persistence.db.models.knowledge import ArtifactEvidenceEmbedding
from podflow.persistence.db.session import owner_transaction


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def get_or_create_clip_embeddings(
    owner_id: uuid.UUID,
    clips: Sequence[EvidenceClip],
    embedder: Embedder,
    *,
    model: str,
    dimensions: int,
) -> list[list[float]]:
    """Reuse embeddings by immutable evidence identity; embed and upsert misses."""
    if not clips:
        return []
    version_ids = {uuid.UUID(clip.artifact_version_id) for clip in clips}
    evidence_ids = [clip.id for clip in clips]
    expected_hashes = {clip.id: _hash_text(clip.text) for clip in clips}

    async with owner_transaction(owner_id) as db:
        cached = list(
            (
                await db.scalars(
                    select(ArtifactEvidenceEmbedding).where(
                        ArtifactEvidenceEmbedding.artifact_version_id.in_(version_ids),
                        ArtifactEvidenceEmbedding.evidence_id.in_(evidence_ids),
                        ArtifactEvidenceEmbedding.embedding_model == model,
                        ArtifactEvidenceEmbedding.dimensions == dimensions,
                    )
                )
            ).all()
        )

    cached_by_id = {item.evidence_id: item for item in cached}
    vectors: dict[str, list[float]] = {}
    missing: list[EvidenceClip] = []
    for clip in clips:
        row = cached_by_id.get(clip.id)
        embedding_is_valid = (
            row is not None
            and isinstance(row.embedding, list)
            and len(row.embedding) == dimensions
            and all(
                isinstance(value, int | float) and math.isfinite(value)
                for value in row.embedding
            )
        )
        if (
            row is not None
            and row.text_hash == expected_hashes[clip.id]
            and embedding_is_valid
        ):
            vectors[clip.id] = row.embedding
        else:
            missing.append(clip)

    event("chat.embedding.cache_lookup", level=logging.DEBUG, model=model, dimensions=dimensions,
          hits=len(vectors), misses=len(missing))
    for start in range(0, len(missing), MAX_BATCH_SIZE):
        batch = missing[start : start + MAX_BATCH_SIZE]
        with step("chat.embedding.documents", model=model, batch_size=len(batch)):
            new_vectors = await embedder.embed_documents([clip.text for clip in batch])
        if len(new_vectors) != len(batch):
            raise ValueError("embedding provider returned an unexpected vector count")
        vectors.update({clip.id: vector for clip, vector in zip(batch, new_vectors, strict=True)})
        await _store_embeddings(
            owner_id,
            batch,
            vectors,
            expected_hashes,
            model=model,
            dimensions=dimensions,
        )

    return [vectors[clip.id] for clip in clips]


async def _store_embeddings(
    owner_id: uuid.UUID,
    clips: Sequence[EvidenceClip],
    vectors: dict[str, list[float]],
    text_hashes: dict[str, str],
    *,
    model: str,
    dimensions: int,
) -> None:
    excluded = insert(ArtifactEvidenceEmbedding).excluded
    statement = insert(ArtifactEvidenceEmbedding).values(
        [
            {
                "artifact_version_id": uuid.UUID(clip.artifact_version_id),
                "evidence_id": clip.id,
                "embedding_model": model,
                "dimensions": dimensions,
                "text_hash": text_hashes[clip.id],
                "embedding": vectors[clip.id],
            }
            for clip in clips
        ]
    )
    statement = statement.on_conflict_do_update(
        index_elements=[
            ArtifactEvidenceEmbedding.artifact_version_id,
            ArtifactEvidenceEmbedding.evidence_id,
            ArtifactEvidenceEmbedding.embedding_model,
            ArtifactEvidenceEmbedding.dimensions,
        ],
        set_={
            "text_hash": excluded.text_hash,
            "embedding": excluded.embedding,
            "created_at": func.now(),
        },
    )
    try:
        async with owner_transaction(owner_id) as db:
            await db.execute(statement)
    except SQLAlchemyError as exc:
        # A cache write is an optimization; the vectors for this turn are still valid.
        failure("chat.embedding.cache_write_failed", exc, model=model, batch_size=len(clips))
