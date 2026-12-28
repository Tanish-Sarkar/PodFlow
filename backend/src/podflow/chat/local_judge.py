"""Loopback-only LM Studio judge; never sends evidence to a remote endpoint."""

import asyncio
import http.client
import json

from podflow.knowledge.provider import ProviderFailure

MAX_RESPONSE_BYTES = 1024 * 1024


class LocalJudge:
    max_evidence_clips = 2

    def __init__(self, port: int, model: str, timeout: float):
        self.port = port
        self.model = model
        self.timeout = timeout

    async def generate_chat(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        return await asyncio.to_thread(self._request, system_prompt, user_prompt, schema)

    def _request(self, system_prompt: str, user_prompt: str, schema: dict) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "max_tokens": 256,
            "response_format": {
                "type": "json_schema", "json_schema": {"name": "assessment", "schema": schema}
            },
        }
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        try:
            conn.request("POST", "/v1/chat/completions", json.dumps(payload).encode(),
                         {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                if response.status != 200:
                    raise ProviderFailure("judge_unavailable")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ProviderFailure("judge_invalid_response")
            content = json.loads(raw)["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ProviderFailure("judge_invalid_response")
            return content
        except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError):
            raise ProviderFailure("judge_unavailable") from None
        finally:
            conn.close()
