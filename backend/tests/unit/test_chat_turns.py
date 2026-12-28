import asyncio
import uuid
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from podflow.chat.answer import ChatAnswer
from podflow.chat.embeddings import EmbeddingFailure
from podflow.chat.evidence import EvidenceCitation, EvidenceClip
from podflow.chat.turns import (
    MAX_EMBEDDING_SECONDS,
    MAX_GENERATION_SECONDS,
    MAX_RETRIEVAL_SECONDS,
    TURN_LEASE,
    TurnInput,
    process_chat_turn,
)


def test_greeting_responds_without_starting_retrieval(monkeypatch):
    turn = TurnInput(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "Hi!", (uuid.uuid4(),), (), (), 1,
    )
    saved = []

    async def claim(*_args):
        return turn

    async def finish(_turn, answer, mode):
        saved.append((answer, mode))

    def unexpected_settings():
        pytest.fail("A greeting should not set up model providers")

    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns.get_settings", unexpected_settings)
    asyncio.run(process_chat_turn(turn.owner_id, turn.conversation_id, turn.message_id))
    assert saved == [
        (ChatAnswer("answered", "Hi! What would you like to know about your sources?", ()), None)
    ]


@pytest.mark.parametrize("backend", ["cloud", "ollama"])
def test_chat_uses_configured_models_and_saves_answer(monkeypatch, backend):
    owner_id = uuid.uuid4()
    clip = EvidenceClip(
        "version:0",
        "version",
        "Operating Systems",
        "finding",
        None,
        "Process scheduling selects the next process to run.",
        (
            EvidenceCitation(
                "version",
                "Operating Systems",
                "source",
                "Scheduler",
                "The scheduler selects the next process.",
                (),
            ),
        ),
    )
    turn = TurnInput(
        uuid.uuid4(),
        uuid.uuid4(),
        owner_id,
        "How does process scheduling work?",
        (uuid.uuid4(),),
        ((str(uuid.uuid4()), {}),),
        (),
        1,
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

        async def generate_chat(self, *_args):
            return '{"score": 0.9, "supported": true}'

    async def claim(*_args):
        return turn

    async def cached_embeddings(*_args, model, dimensions):
        if backend == "cloud":
            raise EmbeddingFailure("embedding_daily_quota_exhausted")
        assert (model, dimensions) == ("ollama:nomic-embed-text", 2)
        return [[1.0, 0.0]]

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

    async def no_sources(*_args):
        return []

    monkeypatch.setattr("podflow.chat.turns.load_sources", no_sources)
    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._clips", lambda _turn: [clip])
    monkeypatch.setattr(
        "podflow.chat.turns.get_settings",
        lambda: SimpleNamespace(
            ai_backend=backend,
            ollama_port=11434,
            ollama_model_id="qwen3:1.7b",
            ollama_context_tokens=4096,
            ollama_embedding_model_id="nomic-embed-text",
            ollama_embedding_dimensions=2,
            gemini_api_key=SecretStr("gemini"),
            gemini_embedding_model_id="gemini-embedding-001",
            gemini_embedding_dimensions=2,
            groq_api_key=SecretStr("groq") if backend == "cloud" else None,
            knowledge_model_id="openai/gpt-oss-20b",
            knowledge_generation_timeout_seconds=10,
            chat_evidence_threshold=0.7,
        ),
    )
    if backend == "ollama":
        monkeypatch.setattr("podflow.chat.turns.OllamaEmbedder", FakeEmbedder)
        monkeypatch.setattr("podflow.chat.turns.OllamaProvider", FakeGroqProvider)
    else:
        monkeypatch.setattr("podflow.chat.turns.GeminiEmbedder", FakeEmbedder)
        monkeypatch.setattr("podflow.chat.turns.GroqProvider", FakeGroqProvider)
    monkeypatch.setattr("podflow.chat.turns.get_or_create_clip_embeddings", cached_embeddings)
    monkeypatch.setattr("podflow.chat.turns.generate_chat_answer", generate)
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns._finish_failure", fail)
    monkeypatch.setattr("podflow.chat.turns._is_answered", is_answered)

    asyncio.run(process_chat_turn(owner_id, turn.conversation_id, turn.message_id))

    assert [item.id for item in calls["clips"]] == [clip.id]
    assert calls["answer"].content == "The scheduler selects a process."
    assert calls["retrieval_mode"] == ("keyword_fallback" if backend == "cloud" else "hybrid")


def test_missing_embedding_key_uses_keyword_fallback(monkeypatch):
    owner_id = uuid.uuid4()
    clip = EvidenceClip(
        "version:0",
        "version",
        "Operating Systems",
        "finding",
        None,
        "Process scheduling selects the next process to run.",
        (),
    )
    turn = TurnInput(
        uuid.uuid4(),
        uuid.uuid4(),
        owner_id,
        "How does process scheduling work?",
        (uuid.uuid4(),),
        ((str(uuid.uuid4()), {}),),
        (),
        1,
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

    async def no_sources(*_args):
        return []

    monkeypatch.setattr("podflow.chat.turns.load_sources", no_sources)
    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._clips", lambda _turn: [clip])
    monkeypatch.setattr(
        "podflow.chat.turns.get_settings",
        lambda: SimpleNamespace(
            ai_backend="cloud",
            gemini_api_key=None,
            gemini_embedding_model_id="gemini-embedding-001",
            gemini_embedding_dimensions=2,
            groq_api_key=SecretStr("groq"),
            knowledge_model_id="openai/gpt-oss-20b",
            knowledge_generation_timeout_seconds=10,
            chat_evidence_threshold=0.7,
        ),
    )
    monkeypatch.setattr("podflow.chat.turns.GroqProvider", lambda *_args, **_kwargs: object())
    monkeypatch.setattr("podflow.chat.turns.generate_chat_answer", generate)
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns._finish_failure", fail)
    monkeypatch.setattr("podflow.chat.turns._is_answered", is_answered)

    asyncio.run(process_chat_turn(owner_id, turn.conversation_id, turn.message_id))

    assert modes == ["keyword_fallback"]


def test_unrelated_keyword_clip_is_not_sent_to_answer_generation(monkeypatch):
    owner_id = uuid.uuid4()
    unrelated = EvidenceClip(
        "water",
        "version",
        "Water",
        "finding",
        None,
        "The water is blue and calm.",
        (),
    )
    turn = TurnInput(
        uuid.uuid4(),
        uuid.uuid4(),
        owner_id,
        "What is the ocean temperature?",
        (uuid.uuid4(),),
        ((str(uuid.uuid4()), {}),),
        (),
        1,
    )
    saved = {}

    class ProviderMustNotBeCalled:
        async def generate_chat(self, *_args, **_kwargs):
            pytest.fail("answer generation must not receive unrelated clips")

    async def claim(*_args):
        return turn

    async def finish(_turn, answer, retrieval_mode):
        saved["answer"] = answer
        saved["retrieval_mode"] = retrieval_mode

    async def fail(*_args):
        pytest.fail("insufficient evidence is a successful turn result")

    async def is_answered(_turn):
        return True

    async def no_sources(*_args):
        return []

    monkeypatch.setattr("podflow.chat.turns.load_sources", no_sources)
    monkeypatch.setattr("podflow.chat.turns._claim_turn", claim)
    monkeypatch.setattr("podflow.chat.turns._clips", lambda _turn: [unrelated])
    monkeypatch.setattr(
        "podflow.chat.turns.get_settings",
        lambda: SimpleNamespace(
            ai_backend="cloud",
            gemini_api_key=None,
            gemini_embedding_model_id="gemini-embedding-001",
            gemini_embedding_dimensions=2,
            groq_api_key=SecretStr("groq"),
            knowledge_model_id="openai/gpt-oss-20b",
            knowledge_generation_timeout_seconds=10,
            chat_evidence_threshold=0.7,
        ),
    )
    monkeypatch.setattr(
        "podflow.chat.turns.GroqProvider", lambda *_args, **_kwargs: ProviderMustNotBeCalled()
    )
    monkeypatch.setattr("podflow.chat.turns._finish_success", finish)
    monkeypatch.setattr("podflow.chat.turns._finish_failure", fail)
    monkeypatch.setattr("podflow.chat.turns._is_answered", is_answered)

    asyncio.run(process_chat_turn(owner_id, turn.conversation_id, turn.message_id))

    assert saved["answer"].status == "insufficient"
    assert saved["answer"].citations == ()
    assert saved["retrieval_mode"] == "keyword_fallback"


def test_turn_lease_covers_bounded_retrieval_and_generation_stages():
    # Retrieval has a shared budget, followed by generation.
    attempt_budget = MAX_RETRIEVAL_SECONDS + MAX_GENERATION_SECONDS

    assert MAX_RETRIEVAL_SECONDS == MAX_EMBEDDING_SECONDS * 4 == 300
    assert attempt_budget == 375
    assert attempt_budget > 120  # The previous two-minute lease could expire mid-attempt.
    assert TURN_LEASE.total_seconds() >= attempt_budget + 30
