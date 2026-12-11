"""Versioned model output and persisted knowledge artifact contracts."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GeneratedReference(_StrictModel):
    passage_ids: list[str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def require_unique_passages(self) -> "GeneratedReference":
        if len(set(self.passage_ids)) != len(self.passage_ids):
            raise ValueError("reference passage ids must be unique")
        return self


class GeneratedFinding(_StrictModel):
    text: str = Field(min_length=1, max_length=1200)
    references: list[GeneratedReference] = Field(min_length=1, max_length=8)


class GeneratedSection(_StrictModel):
    heading: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=4000)
    references: list[GeneratedReference] = Field(min_length=1, max_length=8)


class GeneratedKnowledge(_StrictModel):
    """Provider's JSON contract. All citations are passage IDs, never free-form URLs."""

    schema_version: Literal["1.0"]
    title: str = Field(min_length=1, max_length=180)
    summary: str = Field(min_length=1, max_length=1600)
    evidence_assessment: Literal["sufficient", "insufficient"]
    sections: list[GeneratedSection] = Field(max_length=40)
    key_findings: list[GeneratedFinding] = Field(max_length=40)
    relationships: list[GeneratedFinding] = Field(max_length=20)
    open_questions: list[str] = Field(max_length=30)
    limitations: list[str] = Field(max_length=30)


class ArtifactReference(_StrictModel):
    passage_id: str
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    source_title: str
    source_url: str | None = None
    excerpt: str
    locators: list[dict]


class ArtifactStatement(_StrictModel):
    text: str
    references: list[ArtifactReference] = Field(min_length=1, max_length=8)


class ArtifactSection(_StrictModel):
    heading: str
    content: str
    references: list[ArtifactReference] = Field(min_length=1, max_length=8)


class KnowledgeArtifactContent(_StrictModel):
    """Immutable persisted artifact content, ready for reads and later exports."""

    schema_version: Literal["1.0"]
    title: str
    summary: str
    evidence_assessment: Literal["sufficient", "insufficient"]
    sections: list[ArtifactSection]
    key_findings: list[ArtifactStatement]
    relationships: list[ArtifactStatement]
    open_questions: list[str]
    limitations: list[str]
    sources: list[dict]


class KnowledgeGenerationRequest(_StrictModel):
    resource_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def require_unique_resources(self) -> "KnowledgeGenerationRequest":
        if len(set(self.resource_ids)) != len(self.resource_ids):
            raise ValueError("resource ids must be unique")
        return self


class KnowledgeRunRead(_StrictModel):
    run_id: uuid.UUID
    status: Literal["running", "succeeded", "failed"]
    failure_code: str | None = None
    artifact_id: uuid.UUID | None = None
    artifact_version_id: uuid.UUID | None = None
