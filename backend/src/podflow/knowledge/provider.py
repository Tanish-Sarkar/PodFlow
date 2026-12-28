"""Groq chat-completions adapter with bounded timeouts and redacted failures."""

import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Protocol

from pydantic import SecretStr

from podflow.core.event_log import event
from podflow.schemas.knowledge_artifact import GeneratedKnowledge

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_OUTPUT_TOKENS = 8192


class ProviderFailure(RuntimeError):
    """Safe provider failure code; never includes source text or provider response bodies."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class KnowledgeProvider(Protocol):
    async def generate(
        self, system_prompt: str, user_prompt: str, *, passage_ids: list[str]
    ) -> str: ...


class GroqProvider:
    def __init__(self, api_key: SecretStr, model: str, timeout_seconds: float = 45):
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds

    async def generate(
        self, system_prompt: str, user_prompt: str, *, passage_ids: list[str]
    ) -> str:
        return await asyncio.to_thread(self._request, system_prompt, user_prompt)

    async def generate_chat(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        return await asyncio.to_thread(
            self._request,
            system_prompt,
            user_prompt,
            "podflow_chat_answer_v1",
            schema,
        )

    def _request(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_name: str = "knowledge_artifact_v1",
        schema: dict | None = None,
    ) -> str:
        body = json.dumps(
            {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0,
                "reasoning_effort": "low",
                "max_completion_tokens": MAX_OUTPUT_TOKENS,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": schema_name,
                        "strict": True,
                        "schema": schema or GeneratedKnowledge.model_json_schema(),
                    },
                },
            },
            ensure_ascii=False,
        ).encode()
        request = urllib.request.Request(
            GROQ_CHAT_COMPLETIONS_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key.get_secret_value()}",
                "Content-Type": "application/json",
                "User-Agent": "PodFlow-knowledge-artifact/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_seconds) as response:
                event("model.http.response", level=logging.DEBUG, provider="groq",
                      operation=schema_name, status_code=getattr(response, "status", None))
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            event("model.http.response", level=logging.WARNING, provider="groq",
                  operation=schema_name, status_code=exc.code)
            code = {
                400: "provider_invalid_request",
                401: "provider_auth_failed",
                403: "provider_access_denied",
                413: "provider_input_too_large",
                429: "provider_rate_limited",
            }.get(exc.code, "provider_unavailable" if exc.code >= 500 else "provider_failed")
            raise ProviderFailure(code) from None
        except (TimeoutError, urllib.error.URLError, OSError):
            raise ProviderFailure("provider_timeout") from None
        except (ValueError, TypeError):
            raise ProviderFailure("provider_invalid_response") from None

        try:
            content = result["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderFailure("provider_invalid_response") from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderFailure("provider_invalid_response")
        return content
