import asyncio
import uuid
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from podflow.chat.answer import ChatAnswer
from podflow.chat.embeddings import EmbeddingFailure
from podflow.chat.evidence import EvidenceCitation, EvidenceClip
from podflow.chat.turns import TurnInput, process_chat_turn


def test_embedding_outage_uses_keyword_fallback_and_saves_answer(monkeypatch):
    owner_id = uuid.uuid4()
    clip = EvidenceClip(
        "version:0", "version", "Operating Systems", "finding", None,
        "Process scheduling selects the next process to run.",
        (EvidenceCitation("version", "Operating Systems", "source", "Scheduler",
                          "The scheduler selects the next process.", ()),),
    )
    turn = TurnInput(
        uuid.uuid4(), uuid.uuid4(), owner_id, "How does process scheduling work?",
        (uuid.uuid4(),), ((str(uuid.uuid4()), {}),), (), 1,
    )
    calls = {}

    class FakeEmbedder:
        def __init__(self, *_args, **_kwargs):
            pass

        async def embed_query(self, _query):
            return [1.0, 0.0]

    class FakeGroqProvider:
        def __init__(self, *_args, **_kwargs):
            pass

    async def claim(*_args):
        return turn

    async def missing_embeddings(*_args, **_kwargs):
        raise EmbeddingFailure("embedding_daily_quota_exhausted")

    async def generate(_question, clips, _provider, _history):
        calls["clips"] = clips
        return ChatAnswer("answered", "The scheduler selects a process.", ())

    async def finish(_turn, answer, retrieval_mode):
        calls["answer"] = answer
        calls["retrieval_mode"] = retrieval_mode

    async def fail(*_args):
        pytest.fail("embedding quota failure must not fail the chat turn")

    async def is_answered(_turn):
        return True

    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._clips", lambda _turn: [clip])
    monkeypatch.setattr("podflow.chat.turns.get_settings", lambda: SimpleNamespace(
        gemini_api_key=SecretStr("gemini"), gemini_embedding_model_id="gemini-embedding-001",
        gemini_embedding_dimensions=2, groq_api_key=SecretStr("groq"),
        knowledge_model_id="openai/gpt-oss-20b", knowledge_generation_timeout_seconds=10,
    ))
    monkeypatch.setattr("podflow.chat.turns.GeminiEmbedder", FakeEmbedder)
    monkeypatch.setattr(
        "podflow.chat.turns.get_or_create_clip_embeddings", missing_embeddings
    )
    monkeypatch.setattr("podflow.chat.turns.GroqProvider", FakeGroqProvider)
    monkeypatch.setattr("podflow.chat.turns.generate_chat_answer", generate)
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns._finish_failure", fail)
    monkeypatch.setattr("podflow.chat.turns._is_answered", is_answered)

    asyncio.run(process_chat_turn(owner_id, turn.conversation_id, turn.message_id))

    assert [item.id for item in calls["clips"]] == [clip.id]
    assert calls["answer"].content == "The scheduler selects a process."
    assert calls["retrieval_mode"] == "keyword_fallback"


def test_missing_embedding_key_uses_keyword_fallback(monkeypatch):
    owner_id = uuid.uuid4()
    clip = EvidenceClip(
        "version:0", "version", "Operating Systems", "finding", None,
        "Process scheduling selects the next process to run.", (),
    )
    turn = TurnInput(
        uuid.uuid4(), uuid.uuid4(), owner_id, "How does process scheduling work?",
        (uuid.uuid4(),), ((str(uuid.uuid4()), {}),), (), 1,
    )
    modes = []

    async def claim(*_args):
        return turn

    async def generate(_question, clips, _provider, _history):
        assert clips == [clip]
        return ChatAnswer("insufficient", "No citable clips.", ())

    async def finish(_turn, _answer, retrieval_mode):
        modes.append(retrieval_mode)

    async def fail(*_args):
        pytest.fail("missing Gemini credentials must not fail chat")

    async def is_answered(_turn):
        return True

    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._clips", lambda _turn: [clip])
    monkeypatch.setattr("podflow.chat.turns.get_settings", lambda: SimpleNamespace(
        gemini_api_key=None, gemini_embedding_model_id="gemini-embedding-001",
        gemini_embedding_dimensions=2, groq_api_key=SecretStr("groq"),
        knowledge_model_id="openai/gpt-oss-20b", knowledge_generation_timeout_seconds=10,
    ))
    monkeypatch.setattr("podflow.chat.turns.GroqProvider", lambda *_args, **_kwargs: object())
    monkeypatch.setattr("podflow.chat.turns.generate_chat_answer", generate)
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns._finish_failure", fail)
    monkeypatch.setattr("podflow.chat.turns._is_answered", is_answered)

    asyncio.run(process_chat_turn(owner_id, turn.conversation_id, turn.message_id))

    assert modes == ["keyword_fallback"]
