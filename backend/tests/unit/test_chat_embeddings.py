import asyncio
import io
import json
import urllib.error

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
