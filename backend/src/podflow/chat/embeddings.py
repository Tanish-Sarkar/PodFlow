"""Google Gemini embedding adapter for bounded artifact-memory retrieval."""

import asyncio
import email.utils
import json
import logging
import math
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from pydantic import SecretStr

from podflow.chat.retrieval import MAX_CLIPS, Embedder
from podflow.core.event_log import event

GEMINI_EMBEDDING_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
MAX_TEXT_CHARS = 12_000
MAX_BATCH_SIZE = 100
MAX_HTTP_RETRIES = 2
MAX_RETRY_DELAY_SECONDS = 8.0
RETRY_JITTER_SECONDS = 0.25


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
        timeout_seconds: float = 12,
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
        result = self._request_with_retries(request)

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

    def _request_with_retries(self, request: urllib.request.Request) -> dict:
        for attempt in range(MAX_HTTP_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                    event("model.http.response", level=logging.DEBUG, provider="gemini",
                          operation="embed", attempt=attempt + 1,
                          status_code=getattr(response, "status", None))
                    result = json.load(response)
                if not isinstance(result, dict):
                    raise EmbeddingFailure("embedding_invalid_response")
                return result
            except urllib.error.HTTPError as exc:
                body = exc.read()
                error = _provider_error(exc, body)
                event("model.http.response", level=logging.WARNING, provider="gemini",
                      operation="embed", attempt=attempt + 1, status_code=exc.code,
                      failure_code=error.code)
                if error.code == "embedding_daily_quota_exhausted":
                    raise EmbeddingFailure(error.code) from None
                if not error.retryable or attempt >= MAX_HTTP_RETRIES:
                    raise EmbeddingFailure(error.code) from None
                delay = error.retry_after_seconds
                if delay is None:
                    delay = min(2**attempt, MAX_RETRY_DELAY_SECONDS)
                if delay > MAX_RETRY_DELAY_SECONDS:
                    code = (
                        "embedding_retry_later"
                        if error.code == "embedding_rate_limited"
                        else error.code
                    )
                    raise EmbeddingFailure(code) from None
                event("model.http.retry", level=logging.DEBUG, provider="gemini",
                      operation="embed", attempt=attempt + 1, delay_seconds=delay)
                time.sleep(delay + random.uniform(0, RETRY_JITTER_SECONDS))
            except (TimeoutError, urllib.error.URLError, OSError):
                if attempt >= MAX_HTTP_RETRIES:
                    raise EmbeddingFailure("embedding_timeout") from None
                delay = min(2**attempt, MAX_RETRY_DELAY_SECONDS)
                event("model.http.retry", level=logging.DEBUG, provider="gemini",
                      operation="embed", attempt=attempt + 1, delay_seconds=delay)
                time.sleep(delay + random.uniform(0, RETRY_JITTER_SECONDS))
            except (ValueError, TypeError):
                raise EmbeddingFailure("embedding_invalid_response") from None
        raise EmbeddingFailure("embedding_unavailable")


class _ProviderError:
    def __init__(
        self,
        code: str,
        *,
        retryable: bool,
        retry_after_seconds: float | None = None,
    ):
        self.code = code
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds


def _provider_error(exc: urllib.error.HTTPError, body: bytes) -> _ProviderError:
    if exc.code == 402:
        return _ProviderError("embedding_billing_required", retryable=False)
    codes = {
        400: "embedding_invalid_request",
        401: "embedding_auth_failed",
        403: "embedding_access_denied",
        408: "embedding_timeout",
        429: "embedding_rate_limited",
    }
    code = codes.get(exc.code, "embedding_unavailable" if exc.code >= 500 else "embedding_failed")
    payload = {}
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
            payload = parsed["error"]
    except (ValueError, TypeError):
        pass

    details = payload.get("details", [])
    if not isinstance(details, list):
        details = []
    quota_ids = []
    for item in details:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("quotaId"), str):
            quota_ids.append(item["quotaId"])
        violations = item.get("violations", [])
        if isinstance(violations, list):
            quota_ids.extend(
                violation["quotaId"]
                for violation in violations
                if isinstance(violation, dict)
                and isinstance(violation.get("quotaId"), str)
            )
    if exc.code == 429 and any("perday" in item.casefold() for item in quota_ids):
        return _ProviderError("embedding_daily_quota_exhausted", retryable=False)

    retry_after = _retry_after_header(exc)
    for item in details:
        type_name = item.get("@type") if isinstance(item, dict) else None
        if not isinstance(type_name, str) or not type_name.endswith("RetryInfo"):
            continue
        duration = item.get("retryDelay", "")
        match = re.fullmatch(r"(\d+(?:\.\d+)?)s", duration) if isinstance(duration, str) else None
        if match:
            retry_after = float(match.group(1))
            break

    return _ProviderError(
        code,
        retryable=exc.code in {408, 429, 500, 502, 503, 504},
        retry_after_seconds=retry_after,
    )


def _retry_after_header(exc: urllib.error.HTTPError) -> float | None:
    value = exc.headers.get("Retry-After") if exc.headers else None
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = email.utils.parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None
