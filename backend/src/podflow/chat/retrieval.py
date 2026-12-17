"""Bounded hybrid retrieval over already-projected artifact memory clips."""

import math
import re
from dataclasses import dataclass

from podflow.chat.evidence import EvidenceClip

TOKEN = re.compile(r"[\w'-]+", re.UNICODE)
MAX_CLIPS = 200
MAX_QUERY_CHARS = 2_000
DEFAULT_TOP_K = 8
RRF_K = 60
STOP_WORDS = frozenset(
    "a an and are as at be by can could did do does for from had has have how i in "
    "into is it may might of on or should that the their then there these they this "
    "those to was were what when where which who why will with would you your".split()
)


class Embedder:
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError

    async def embed_query(self, text: str) -> list[float]:
        raise NotImplementedError


@dataclass(frozen=True)
class RankedClip:
    clip: EvidenceClip
    score: float


def _terms(text: str) -> set[str]:
    return {
        term.casefold()
        for term in TOKEN.findall(text)
        if len(term) > 1 and term.casefold() not in STOP_WORDS
    }


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(sum(a * a for a in left) * sum(b * b for b in right))
    return dot / norm if norm else 0.0


def rank_clips(
    query: str,
    clips: list[EvidenceClip],
    query_embedding: list[float],
    clip_embeddings: list[list[float]],
    *,
    top_k: int = DEFAULT_TOP_K,
) -> list[RankedClip]:
    """Fuse lexical overlap and cosine ranks; caller supplies only authorized scope."""
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("query exceeds retrieval limit")
    if len(clips) > MAX_CLIPS or len(clips) != len(clip_embeddings):
        raise ValueError("invalid evidence set")
    if not clips or top_k < 1:
        return []
    query_terms = _terms(query)
    lexical = sorted(
        range(len(clips)),
        key=lambda i: (len(query_terms & _terms(clips[i].text)), -i),
        reverse=True,
    )
    semantic = sorted(
        range(len(clips)),
        key=lambda i: (_cosine(query_embedding, clip_embeddings[i]), -i),
        reverse=True,
    )
    fused = [0.0] * len(clips)
    for ranking in (lexical, semantic):
        for rank, index in enumerate(ranking, start=1):
            fused[index] += 1 / (RRF_K + rank)
    indexes = sorted(range(len(clips)), key=lambda i: (-fused[i], i))[:top_k]
    return [RankedClip(clips[i], fused[i]) for i in indexes]


def rank_lexical_clips(
    query: str,
    clips: list[EvidenceClip],
    *,
    top_k: int = DEFAULT_TOP_K,
) -> list[RankedClip]:
    """Return only clips with query-term overlap for degraded retrieval mode."""
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("query exceeds retrieval limit")
    if len(clips) > MAX_CLIPS:
        raise ValueError("invalid evidence set")
    if not clips or top_k < 1:
        return []
    query_terms = _terms(query)
    scored = [
        (index, len(query_terms & _terms(clip.text)))
        for index, clip in enumerate(clips)
    ]
    relevant = sorted(
        ((index, score) for index, score in scored if score > 0),
        key=lambda item: (-item[1], item[0]),
    )[:top_k]
    return [RankedClip(clips[index], float(score)) for index, score in relevant]
