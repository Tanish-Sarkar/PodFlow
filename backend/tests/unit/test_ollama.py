import asyncio
import json
from unittest.mock import MagicMock

import pytest

from podflow.chat.embeddings import EmbeddingFailure
from podflow.knowledge.provider import ProviderFailure
from podflow.ollama import OllamaEmbedder, OllamaProvider


def mock_ollama(monkeypatch, payload, status=200):
    connection = MagicMock()
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = status
    response.read.return_value = json.dumps(payload).encode()
    factory = MagicMock(return_value=connection)
    monkeypatch.setattr("podflow.ollama.http.client.HTTPConnection", factory)
    return factory, connection


def test_generation_sends_the_artifact_schema_over_loopback(monkeypatch):
    factory, connection = mock_ollama(
        monkeypatch, {"done": True, "message": {"content": '{"title":"Example"}'}}
    )

    provider = OllamaProvider(11434, "qwen3:1.7b", 4096, 45)
    result = asyncio.run(provider.generate("Rules", "Text", passage_ids=["source:p1"]))

    assert result == '{"title":"Example"}'
    factory.assert_called_once_with("127.0.0.1", 11434, timeout=45)
    method, path, body, _ = connection.request.call_args.args
    assert (method, path) == ("POST", "/api/chat")
    request = json.loads(body)
    reference = request["format"]["$defs"]["GeneratedReference"]
    assert reference["properties"]["passage_ids"]["items"]["enum"] == ["source:p1"]
    assert request["think"] is False
    assert request["truncate"] is False
    assert request["shift"] is False
    assert request["options"]["num_ctx"] == 4096
    connection.close.assert_called_once()


def test_nomic_uses_different_prefixes_for_documents_and_questions(monkeypatch):
    _, connection = mock_ollama(monkeypatch, {"embeddings": [[0.5, 0.5]]})
    embedder = OllamaEmbedder(11434, "nomic-embed-text", 2)

    assert asyncio.run(embedder.embed_documents(["Evidence"])) == [[0.5, 0.5]]
    assert asyncio.run(embedder.embed_query("Question?")) == [0.5, 0.5]

    calls = connection.request.call_args_list
    assert [call.args[1] for call in calls] == ["/api/embed", "/api/embed"]
    requests = [json.loads(call.args[2]) for call in calls]
    assert [request["input"] for request in requests] == [
        ["search_document: Evidence"],
        ["search_query: Question?"],
    ]
    assert all(request["truncate"] is False for request in requests)


def test_wrong_embedding_dimensions_fail_without_using_bad_vectors(monkeypatch):
    mock_ollama(monkeypatch, {"embeddings": [[0.5]]})
    with pytest.raises(EmbeddingFailure, match="embedding_invalid_response"):
        asyncio.run(OllamaEmbedder(11434, "nomic-embed-text", 2).embed_query("Question"))


def test_missing_model_does_not_expose_the_provider_body(monkeypatch):
    _, connection = mock_ollama(monkeypatch, {"error": "private text"}, status=404)
    with pytest.raises(ProviderFailure, match="^ollama_model_missing$"):
        provider = OllamaProvider(11434, "qwen3:1.7b", 4096, 45)
        asyncio.run(provider.generate("Rules", "Text", passage_ids=["source:p1"]))
    connection.close.assert_called_once()


def test_truncated_model_output_is_rejected(monkeypatch):
    mock_ollama(monkeypatch, {"done": True, "done_reason": "length", "message": {"content": "{}"}})
    with pytest.raises(ProviderFailure, match="ollama_output_limit"):
        provider = OllamaProvider(11434, "qwen3:1.7b", 4096, 45)
        asyncio.run(provider.generate("Rules", "Text", passage_ids=["source:p1"]))
