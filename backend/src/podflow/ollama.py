"""Local model adapters for Ollama's native chat and embedding endpoints."""

import asyncio
import http.client
import json
import logging
import math

from podflow.chat.embeddings import MAX_TEXT_CHARS, EmbeddingFailure
from podflow.chat.retrieval import MAX_CLIPS, Embedder
from podflow.core.event_log import event
from podflow.knowledge.provider import ProviderFailure
from podflow.schemas.knowledge_artifact import GeneratedKnowledge

MAX_RESPONSE_BYTES = 16 * 1024 * 1024
EMBEDDING_BATCH_SIZE = 16


def _post(port: int, path: str, payload: dict, timeout: float) -> dict:
    # A direct loopback connection ignores system proxies and never follows redirects.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(
            "POST", path, json.dumps(payload).encode(), {"Content-Type": "application/json"}
        )
        with connection.getresponse() as response:
            event("model.http.response",
                  level=logging.DEBUG if response.status == 200 else logging.WARNING,
                  provider="ollama", operation=path, status_code=response.status)
            if response.status != 200:
                code = {
                    400: "provider_invalid_request",
                    404: "ollama_model_missing",
                    413: "provider_input_too_large",
                }.get(response.status, "provider_unavailable")
                raise ProviderFailure(code)
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ProviderFailure("provider_invalid_response")
        result = json.loads(body)
    except TimeoutError:
        raise ProviderFailure("provider_timeout") from None
    except (OSError, http.client.HTTPException):
        raise ProviderFailure("provider_unavailable") from None
    except ValueError:
        raise ProviderFailure("provider_invalid_response") from None
    finally:
        connection.close()
    if not isinstance(result, dict):
        raise ProviderFailure("provider_invalid_response")
    return result


class OllamaProvider:
    # Keep the assessment and answer inside the small local context window.
    max_evidence_clips = 2

    def __init__(
        self, port: int, model: str, context_tokens: int, timeout_seconds: float, *,
        compact_artifact: bool = False,
    ):
        self._port = port
        self._model = model
        self._context_tokens = context_tokens
        self._timeout_seconds = timeout_seconds
        self._compact_artifact = compact_artifact

    async def generate(
        self, system_prompt: str, user_prompt: str, *, passage_ids: list[str]
    ) -> str:
        schema = GeneratedKnowledge.model_json_schema()
        citations = schema["$defs"]["GeneratedReference"]["properties"]["passage_ids"]
        citations["items"]["enum"] = passage_ids
        citations["maxItems"] = min(citations["maxItems"], len(passage_ids))
        if self._compact_artifact:
            props = schema["properties"]
            props["summary"]["maxLength"] = 400
            for field, limit in (
                ("sections", 2), ("key_findings", 3), ("relationships", 1),
                ("open_questions", 2), ("limitations", 2),
            ):
                props[field]["maxItems"] = limit
            for name in ("GeneratedSection", "GeneratedFinding"):
                schema["$defs"][name]["properties"]["references"]["maxItems"] = 2
            schema["$defs"]["GeneratedSection"]["properties"]["content"]["maxLength"] = 900
            schema["$defs"]["GeneratedFinding"]["properties"]["text"]["maxLength"] = 330
            citations["maxItems"] = min(citations["maxItems"], 2)
        return await self.generate_chat(system_prompt, user_prompt, schema)

    async def generate_chat(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        result = await asyncio.to_thread(
            _post,
            self._port,
            "/api/chat",
            {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "format": schema,
                "stream": False,
                "think": False,
                "truncate": False,
                "shift": False,
                "options": {
                    "num_ctx": self._context_tokens,
                    "num_predict": min(2048, self._context_tokens // 2),
                    "temperature": 0,
                },
            },
            self._timeout_seconds,
        )
        if result.get("done_reason") == "length":
            raise ProviderFailure("ollama_output_limit")
        message = result.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if result.get("done") is not True or not isinstance(content, str) or not content.strip():
            raise ProviderFailure("provider_invalid_response")
        return content


class OllamaEmbedder(Embedder):
    def __init__(self, port: int, model: str, dimensions: int):
        self._port = port
        self._model = model
        self._dimensions = dimensions

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts or len(texts) > MAX_CLIPS:
            raise EmbeddingFailure("embedding_input_limit")
        vectors = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[start : start + EMBEDDING_BATCH_SIZE]
            vectors.extend(await self._embed(batch, "search_document"))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "search_query"))[0]

    async def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        if any(not text.strip() or len(text) > MAX_TEXT_CHARS for text in texts):
            raise EmbeddingFailure("embedding_input_limit")
        if self._model.split(":", 1)[0] == "nomic-embed-text":
            texts = [f"{task}: {text}" for text in texts]
        try:
            result = await asyncio.to_thread(
                _post,
                self._port,
                "/api/embed",
                {
                    "model": self._model,
                    "input": texts,
                    "dimensions": self._dimensions,
                    "truncate": False,
                },
                30,
            )
        except ProviderFailure as exc:
            raise EmbeddingFailure(exc.code) from None
        vectors = result.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise EmbeddingFailure("embedding_invalid_response")
        for vector in vectors:
            if not isinstance(vector, list) or len(vector) != self._dimensions or any(
                type(value) not in (int, float) or not math.isfinite(value) for value in vector
            ):
                raise EmbeddingFailure("embedding_invalid_response")
        return vectors
