import asyncio
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from podflow.knowledge import runs
from podflow.knowledge.validation import InvalidGeneratedArtifact


def reservation():
    return runs.RunReservation(uuid.uuid4(), "running", True, 1)


@pytest.mark.parametrize("backend", ["cloud", "ollama"])
def test_invalid_model_output_fails_the_run_without_publishing(monkeypatch, backend):
    owner_id = uuid.uuid4()
    attempt = reservation()
    marked_failed = []
    published = []

    @asynccontextmanager
    async def transaction(_owner):
        yield object()

    async def read_sources(_db, _owner, _run_id):
        return []

    async def generate(_sources, _provider):
        raise InvalidGeneratedArtifact("bad result")

    async def mark_failed(_owner, _run_id, _attempt, code):
        marked_failed.append(code)

    class FakeProvider:
        def __init__(self, *_args, **_kwargs):
            pass

    monkeypatch.setattr(runs, "owner_transaction", transaction)
    monkeypatch.setattr(runs, "_read_pinned_sources", read_sources)
    monkeypatch.setattr(runs, "generate_artifact_content", generate)
    monkeypatch.setattr(runs, "plan_artifact_batches", lambda sources, **_kwargs: [sources])
    monkeypatch.setattr(runs, "_mark_failed", mark_failed)
    monkeypatch.setattr(runs, "_publish", lambda *args: published.append(args))
    monkeypatch.setattr(
        runs, "GroqProvider" if backend == "cloud" else "OllamaProvider", FakeProvider
    )
    monkeypatch.setattr(runs, "get_settings", lambda: SimpleNamespace(
        ai_backend=backend,
        ollama_port=11434,
        ollama_model_id="qwen3:1.7b",
        ollama_context_tokens=4096,
        groq_api_key=SecretStr("unit-test-key") if backend == "cloud" else None,
        knowledge_model_id="openai/gpt-oss-20b",
        knowledge_generation_timeout_seconds=10,
    ))

    result = asyncio.run(runs.execute_knowledge_run(owner_id, attempt))

    assert result.status == "failed"
    assert result.failure_code == "invalid_model_output"
    assert marked_failed == ["invalid_model_output"]
    assert published == []


def test_provider_failure_is_safe_and_retryable(monkeypatch):
    owner_id = uuid.uuid4()
    attempt = reservation()
    marked_failed = []

    @asynccontextmanager
    async def transaction(_owner):
        yield object()

    async def read_sources(_db, _owner, _run_id):
        return []

    async def generate(_sources, _provider):
        raise runs.ProviderFailure("provider_rate_limited")

    async def mark_failed(_owner, _run_id, _attempt, code):
        marked_failed.append(code)

    class FakeProvider:
        def __init__(self, *_args, **_kwargs):
            pass

    monkeypatch.setattr(runs, "owner_transaction", transaction)
    monkeypatch.setattr(runs, "_read_pinned_sources", read_sources)
    monkeypatch.setattr(runs, "generate_artifact_content", generate)
    monkeypatch.setattr(runs, "_mark_failed", mark_failed)
    monkeypatch.setattr(runs, "GroqProvider", FakeProvider)
    monkeypatch.setattr(runs, "get_settings", lambda: SimpleNamespace(
        ai_backend="cloud",
        groq_api_key=SecretStr("unit-test-key"),
        knowledge_model_id="openai/gpt-oss-20b",
        knowledge_generation_timeout_seconds=10,
    ))

    result = asyncio.run(runs.execute_knowledge_run(owner_id, attempt))

    assert result.status == "failed"
    assert result.failure_code == "provider_rate_limited"
    assert marked_failed == ["provider_rate_limited"]
