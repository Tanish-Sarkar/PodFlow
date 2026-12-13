"""Google Gemini embedding adapter for bounded artifact-memory retrieval."""

import asyncio
import json
import math
import urllib.error
import urllib.parse
import urllib.request

from pydantic import SecretStr

from podflow.chat.retrieval import MAX_CLIPS, Embedder

GEMINI_EMBEDDING_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
MAX_TEXT_CHARS = 12_000
MAX_BATCH_SIZE = 100


class EmbeddingFailure(RuntimeError):
    """Safe embedding error code; excludes request text, keys, and provider bodies."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class GeminiEmbedder(Embedder):
    def __init__(
        self,
        api_key: SecretStr,
        model: str = "gemini-embedding-001",
        dimensions: int = 768,
        timeout_seconds: float = 20,
    ):
        self._api_key = api_key
        self._model = model
        self._dimensions = dimensions
        self._timeout_seconds = timeout_seconds

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts or len(texts) > MAX_CLIPS:
            raise EmbeddingFailure("embedding_input_limit")
        for text in texts:
            self._validate_text(text)
        return await asyncio.to_thread(self._embed_documents, texts)

    async def embed_query(self, text: str) -> list[float]:
        self._validate_text(text)
        vectors = await asyncio.to_thread(
            self._request_vectors,
            [{"text": text, "taskType": "RETRIEVAL_QUERY"}],
        )
        return vectors[0]

    @staticmethod
    def _validate_text(text: str) -> None:
        if not text or len(text) > MAX_TEXT_CHARS:
            raise EmbeddingFailure("embedding_input_limit")

    def _embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), MAX_BATCH_SIZE):
            batch = texts[start : start + MAX_BATCH_SIZE]
            vectors.extend(
                self._request_vectors(
                    [{"text": text, "taskType": "RETRIEVAL_DOCUMENT"} for text in batch]
                )
            )
        return vectors

    def _request_vectors(self, inputs: list[dict[str, str]]) -> list[list[float]]:
        model = urllib.parse.quote(self._model, safe="-")
        body = {
            "requests": [
                {
                    "model": f"models/{self._model}",
                    "content": {"parts": [{"text": item["text"]}]},
                    "taskType": item["taskType"],
                    "outputDimensionality": self._dimensions,
                }
                for item in inputs
            ]
        }
        request = urllib.request.Request(
            GEMINI_EMBEDDING_URL.format(model=model),
            data=json.dumps(body, ensure_ascii=False).encode(),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self._api_key.get_secret_value(),
                "User-Agent": "PodFlow-memory-chat/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            code = {
                400: "embedding_invalid_request",
                401: "embedding_auth_failed",
                403: "embedding_access_denied",
                429: "embedding_rate_limited",
            }.get(exc.code, "embedding_unavailable" if exc.code >= 500 else "embedding_failed")
            raise EmbeddingFailure(code) from None
        except (TimeoutError, urllib.error.URLError, OSError):
            raise EmbeddingFailure("embedding_timeout") from None
        except (ValueError, TypeError):
            raise EmbeddingFailure("embedding_invalid_response") from None

        try:
            vectors = [item["embedding"]["values"] for item in result["embeddings"]]
        except (KeyError, IndexError, TypeError):
            raise EmbeddingFailure("embedding_invalid_response") from None
        if len(vectors) != len(inputs):
            raise EmbeddingFailure("embedding_invalid_response")
        for vector in vectors:
            if (
                not isinstance(vector, list)
                or len(vector) != self._dimensions
                or any(
                    not isinstance(value, int | float) or not math.isfinite(value)
                    for value in vector
                )
            ):
                raise EmbeddingFailure("embedding_invalid_response")
        return vectors
