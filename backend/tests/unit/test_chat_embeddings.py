import asyncio
import io
import json
import urllib.error
from email.message import Message

import pytest
from pydantic import SecretStr

from podflow.chat.embeddings import EmbeddingFailure, GeminiEmbedder


def test_gemini_embedder_sends_task_types_and_returns_vectors(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.data)
        captured["timeout"] = timeout
        count = len(captured["body"]["requests"])
        payload = {
            "embeddings": [
                {"embedding": {"values": [0.1, 0.2]}}
                if index == 0
                else {"embedding": {"values": [0.3, 0.4]}}
                for index in range(count)
            ]
        }
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    embedder = GeminiEmbedder(SecretStr("never-print-this"), dimensions=2)

    documents = asyncio.run(embedder.embed_documents(["clip one", "clip two"]))
    query = asyncio.run(embedder.embed_query("a question"))

    assert documents == [[0.1, 0.2], [0.3, 0.4]]
    assert query == [0.1, 0.2]
    assert captured["body"]["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
    assert captured["body"]["requests"][0]["content"]["parts"][0]["text"] == "a question"
    assert captured["headers"]["X-goog-api-key"] == "never-print-this"


def test_gemini_embedder_rejects_invalid_vector_dimensions(monkeypatch):
    def fake_urlopen(request, timeout):
        return io.BytesIO(json.dumps({"embeddings": [{"embedding": {"values": [0.1]}}]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)
    with pytest.raises(EmbeddingFailure, match="embedding_invalid_response"):
        asyncio.run(embedder.embed_query("question"))


def test_gemini_embedder_redacts_provider_body(monkeypatch):
    def denied(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://example.test", 403, "Forbidden", {}, io.BytesIO(b"private text")
        )

    monkeypatch.setattr("urllib.request.urlopen", denied)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)
    with pytest.raises(EmbeddingFailure, match="embedding_access_denied") as error:
        asyncio.run(embedder.embed_query("question"))
    assert "private text" not in str(error.value)
    assert "secret" not in str(error.value)


def test_gemini_embedder_retries_transient_rate_limit_using_retry_info(monkeypatch):
    calls = []
    sleeps = []
    payload = {
        "embeddings": [{"embedding": {"values": [0.1, 0.2]}}],
    }

    def fake_urlopen(_request, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            body = json.dumps({"error": {"details": [{
                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                "retryDelay": "1.5s",
            }]}}).encode()
            headers = Message()
            raise urllib.error.HTTPError(
                "https://example.test", 429, "Rate limited", headers, io.BytesIO(body)
            )
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    monkeypatch.setattr("podflow.chat.embeddings.time.sleep", sleeps.append)
    monkeypatch.setattr("podflow.chat.embeddings.random.uniform", lambda _a, _b: 0.0)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)

    result = asyncio.run(embedder.embed_query("question"))

    assert result == [0.1, 0.2]
    assert len(calls) == 2
    assert sleeps == [1.5]


def test_gemini_embedder_does_not_retry_408_when_retry_after_exceeds_cap(monkeypatch):
    calls = []
    sleeps = []

    def timeout(*_args, **_kwargs):
        calls.append(True)
        headers = Message()
        headers["Retry-After"] = "60"
        raise urllib.error.HTTPError(
            "https://example.test", 408, "Timeout", headers, io.BytesIO(b"{}")
        )

    monkeypatch.setattr("urllib.request.urlopen", timeout)
    monkeypatch.setattr("podflow.chat.embeddings.time.sleep", sleeps.append)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)

    with pytest.raises(EmbeddingFailure, match="embedding_timeout"):
        asyncio.run(embedder.embed_query("question"))

    assert len(calls) == 1
    assert sleeps == []


def test_gemini_embedder_retries_408_using_retry_info(monkeypatch):
    calls = []
    sleeps = []

    def timeout_once(_request, timeout):
        calls.append(True)
        if len(calls) == 1:
            body = json.dumps({"error": {"details": [{
                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                "retryDelay": "1.5s",
            }]}}).encode()
            raise urllib.error.HTTPError(
                "https://example.test", 408, "Timeout", Message(), io.BytesIO(body)
            )
        return io.BytesIO(json.dumps({
            "embeddings": [{"embedding": {"values": [0.1, 0.2]}}],
        }).encode())

    monkeypatch.setattr("urllib.request.urlopen", timeout_once)
    monkeypatch.setattr("podflow.chat.embeddings.time.sleep", sleeps.append)
    monkeypatch.setattr("podflow.chat.embeddings.random.uniform", lambda _a, _b: 0.0)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)

    assert asyncio.run(embedder.embed_query("question")) == [0.1, 0.2]
    assert len(calls) == 2
    assert sleeps == [1.5]


def test_gemini_embedder_does_not_retry_daily_quota_exhaustion(monkeypatch):
    calls = []

    def exhausted(*_args, **_kwargs):
        calls.append(True)
        body = json.dumps({"error": {"details": [{
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{
                "quotaId": "GenerateRequestsPerDayPerModel-FreeTier",
            }],
        }]}}).encode()
        raise urllib.error.HTTPError(
            "https://example.test", 429, "Daily quota exhausted", Message(), io.BytesIO(body)
        )

    monkeypatch.setattr("urllib.request.urlopen", exhausted)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)

    with pytest.raises(EmbeddingFailure, match="embedding_daily_quota_exhausted"):
        asyncio.run(embedder.embed_query("question"))
    assert len(calls) == 1


def test_gemini_embedder_does_not_retry_access_denial(monkeypatch):
    calls = []

    def denied(*_args, **_kwargs):
        calls.append(True)
        raise urllib.error.HTTPError(
            "https://example.test", 403, "Forbidden", Message(), io.BytesIO(b"private text")
        )

    monkeypatch.setattr("urllib.request.urlopen", denied)
    embedder = GeminiEmbedder(SecretStr("secret"), dimensions=2)
    with pytest.raises(EmbeddingFailure, match="embedding_access_denied"):
        asyncio.run(embedder.embed_query("question"))
    assert len(calls) == 1
