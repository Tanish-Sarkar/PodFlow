import asyncio
import io
import json
import urllib.error
import urllib.request
import uuid

import pytest
from pydantic import SecretStr

from podflow.extraction.passages import group_evidence_passages
from podflow.knowledge.generation import (
    GenerationLimitExceeded,
    generate_artifact_content,
)
from podflow.knowledge.provider import GroqProvider, ProviderFailure
from podflow.knowledge.validation import SourceSnapshot


def make_source(text: str) -> SourceSnapshot:
    resource_id, version_id = uuid.uuid4(), uuid.uuid4()
    metadata = {"locators": [{"kind": "page", "page": 1, "start": 0, "end": len(text)}]}
    return SourceSnapshot(
        resource_id=resource_id,
        resource_version_id=version_id,
        version_number=1,
        title="Experimental source",
        source_url="https://example.com",
        extracted_text=text,
        source_metadata=metadata,
        passages=tuple(group_evidence_passages(str(version_id), text, metadata)),
    )


class FakeProvider:
    def __init__(self, result: str):
        self.result = result
        self.prompts = None

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.prompts = (system_prompt, user_prompt)
        return self.result


def generated_json(passage_id: str) -> str:
    return json.dumps({
        "schema_version": "1.0",
        "title": "A knowledge artifact",
        "summary": "A saved and cited overview.",
        "evidence_assessment": "sufficient",
        "sections": [{
            "heading": "Evidence",
            "content": "The source establishes this detail.",
            "references": [{"passage_ids": [passage_id]}],
        }],
        "key_findings": [],
        "relationships": [],
        "open_questions": [],
        "limitations": [],
    })


def test_fake_provider_receives_markdown_and_output_is_bound_to_source():
    source = make_source("The source establishes this detail.")
    provider = FakeProvider(generated_json(source.passages[0].id))

    artifact = asyncio.run(generate_artifact_content([source], provider))

    assert "# Experimental source" in provider.prompts[1]
    assert "<!-- evidence:" in provider.prompts[1]
    assert artifact.sections[0].references[0].resource_version_id == source.resource_version_id


def test_input_limit_is_rejected_before_provider_call():
    source = make_source("x" * 65_537)
    provider = FakeProvider("{}")
    with pytest.raises(GenerationLimitExceeded, match="input_size_limit"):
        asyncio.run(generate_artifact_content([source], provider))
    assert provider.prompts is None


def test_output_byte_limit_is_enforced():
    source = make_source("Small evidence.")
    provider = FakeProvider("x" * 65_537)
    with pytest.raises(GenerationLimitExceeded, match="output_size_limit"):
        asyncio.run(generate_artifact_content([source], provider))


def test_provider_does_not_expose_http_body_or_token_in_failure(monkeypatch):
    provider = GroqProvider(SecretStr("secret-api-token"), "openai/gpt-oss-20b")

    def denied(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://api.groq.com",
            403,
            "Forbidden",
            {},
            io.BytesIO(b"private source content and provider diagnostic"),
        )

    monkeypatch.setattr(urllib.request, "urlopen", denied)
    with pytest.raises(ProviderFailure, match="provider_access_denied") as error:
        provider._request("private prompt", "private source")
    assert "secret-api-token" not in str(error.value)
    assert "private source" not in str(error.value)
    assert "provider diagnostic" not in str(error.value)
