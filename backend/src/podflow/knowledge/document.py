"""Shared, versioned document structure for artifact renderers."""

from dataclasses import dataclass
from typing import Any

from podflow.schemas.knowledge_artifact import (
    ArtifactReference,
    KnowledgeArtifactContent,
)

DOCUMENT_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class DocumentCitation:
    number: int
    reference: ArtifactReference


@dataclass(frozen=True)
class DocumentBlock:
    kind: str
    heading: str | None
    text: str
    citation_numbers: tuple[int, ...] = ()


@dataclass(frozen=True)
class ArtifactDocument:
    schema_version: str
    artifact_version_id: str | None
    title: str
    summary: str
    evidence_assessment: str
    blocks: tuple[DocumentBlock, ...]
    citations: tuple[DocumentCitation, ...]
    sources: tuple[dict[str, Any], ...]


def build_document(
    content: KnowledgeArtifactContent, version_id: str | None = None
) -> ArtifactDocument:
    """Assign stable first-seen citation numbers, deduplicated by evidence passage."""
    citation_numbers: dict[str, int] = {}
    citations: list[DocumentCitation] = []

    def numbers(references: list[ArtifactReference]) -> tuple[int, ...]:
        assigned = []
        for reference in references:
            number = citation_numbers.get(reference.passage_id)
            if number is None:
                number = len(citations) + 1
                citation_numbers[reference.passage_id] = number
                citations.append(DocumentCitation(number, reference))
            if number not in assigned:
                assigned.append(number)
        return tuple(assigned)

    blocks: list[DocumentBlock] = []
    for finding in content.key_findings:
        blocks.append(DocumentBlock("finding", None, finding.text, numbers(finding.references)))
    for section in content.sections:
        blocks.append(
            DocumentBlock("section", section.heading, section.content, numbers(section.references))
        )
    for relationship in content.relationships:
        blocks.append(
            DocumentBlock("relationship", None, relationship.text, numbers(relationship.references))
        )
    for question in content.open_questions:
        blocks.append(DocumentBlock("open_question", None, question))
    for limitation in content.limitations:
        blocks.append(DocumentBlock("limitation", None, limitation))
    return ArtifactDocument(
        DOCUMENT_SCHEMA_VERSION, version_id, content.title, content.summary,
        content.evidence_assessment, tuple(blocks), tuple(citations), tuple(content.sources),
    )


def document_snapshot(document: ArtifactDocument) -> dict[str, Any]:
    """Convert the controlled document tree into JSON-safe public snapshot data."""
    return {
        "document_schema_version": document.schema_version,
        "artifact_version_id": document.artifact_version_id,
        "title": document.title,
        "summary": document.summary,
        "evidence_assessment": document.evidence_assessment,
        "blocks": [
            {"kind": block.kind, "heading": block.heading, "text": block.text,
             "citation_numbers": list(block.citation_numbers)}
            for block in document.blocks
        ],
        "citations": [
            {"number": item.number, **item.reference.model_dump(mode="json")}
            for item in document.citations
        ],
        "sources": list(document.sources),
    }
