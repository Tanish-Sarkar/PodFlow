import asyncio
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

from podflow.chat import embedding_cache
from podflow.chat.embeddings import EmbeddingFailure
from podflow.chat.evidence import EvidenceClip


class FakeScalars:
    def __init__(self, values):
        self.values = values

    def all(self):
        return self.values


class FakeDatabase:
    def __init__(self):
        self.rows = {}

    async def scalars(self, _statement):
        return FakeScalars(list(self.rows.values()))

    async def execute(self, statement):
        for item in statement.rows:
            self.rows[(item["artifact_version_id"], item["evidence_id"],
                       item["embedding_model"], item["dimensions"])] = SimpleNamespace(**item)


class FakeInsert:
    def __init__(self):
        self.rows = []
        self.excluded = SimpleNamespace(text_hash="excluded.hash", embedding="excluded.embedding")

    def values(self, rows):
        self.rows = rows
        return self

    def on_conflict_do_update(self, **_kwargs):
        return self


class FakeEmbedder:
    def __init__(self):
        self.calls = []
        self.fail_on_call = None

    async def embed_documents(self, texts):
        self.calls.append(texts)
        if len(self.calls) == self.fail_on_call:
            raise EmbeddingFailure("embedding_rate_limited")
        return [[float(len(texts)), float(len(text))] for text in texts]

    async def embed_query(self, _text):
        return [0.0, 1.0]


def clip(version_id: uuid.UUID, evidence_id: str, text: str) -> EvidenceClip:
    return EvidenceClip(
        evidence_id, str(version_id), "Artifact", "finding", None, text, ()
    )


def test_clip_vectors_are_cached_per_immutable_version_and_text(monkeypatch):
    owner_id = uuid.uuid4()
    version_id = uuid.uuid4()
    database = FakeDatabase()

    @asynccontextmanager
    async def owner_transaction(requested_owner):
        assert requested_owner == owner_id
        yield database

    monkeypatch.setattr(embedding_cache, "owner_transaction", owner_transaction)
    monkeypatch.setattr(embedding_cache, "insert", lambda _model: FakeInsert())
    embedder = FakeEmbedder()
    clips = [clip(version_id, f"{version_id}:0", "process scheduling")]

    first = asyncio.run(embedding_cache.get_or_create_clip_embeddings(
        owner_id, clips, embedder, model="gemini-embedding-001", dimensions=2
    ))
    second = asyncio.run(embedding_cache.get_or_create_clip_embeddings(
        owner_id, clips, embedder, model="gemini-embedding-001", dimensions=2
    ))

    assert first == second == [[1.0, 18.0]]
    assert embedder.calls == [["process scheduling"]]
    assert len(database.rows) == 1

    changed = [replace(clips[0], text="process scheduling revised")]
    third = asyncio.run(embedding_cache.get_or_create_clip_embeddings(
        owner_id, changed, embedder, model="gemini-embedding-001", dimensions=2
    ))
    assert third == [[1.0, 26.0]]
    assert embedder.calls == [["process scheduling"], ["process scheduling revised"]]


def test_successful_batches_remain_cached_if_a_later_batch_hits_the_limit(monkeypatch):
    owner_id = uuid.uuid4()
    version_id = uuid.uuid4()
    database = FakeDatabase()

    @asynccontextmanager
    async def owner_transaction(requested_owner):
        assert requested_owner == owner_id
        yield database

    monkeypatch.setattr(embedding_cache, "owner_transaction", owner_transaction)
    monkeypatch.setattr(embedding_cache, "insert", lambda _model: FakeInsert())
    embedder = FakeEmbedder()
    embedder.fail_on_call = 2
    clips = [
        clip(version_id, f"{version_id}:{index}", f"clip {index}")
        for index in range(101)
    ]

    with pytest.raises(EmbeddingFailure, match="embedding_rate_limited"):
        asyncio.run(embedding_cache.get_or_create_clip_embeddings(
            owner_id, clips, embedder, model="gemini-embedding-001", dimensions=2
        ))
    assert len(database.rows) == 100

    embedder.fail_on_call = None
    vectors = asyncio.run(embedding_cache.get_or_create_clip_embeddings(
        owner_id, clips, embedder, model="gemini-embedding-001", dimensions=2
    ))

    assert len(vectors) == 101
    assert len(database.rows) == 101
    assert [len(batch) for batch in embedder.calls] == [100, 1, 1]
