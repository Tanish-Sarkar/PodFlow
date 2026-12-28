"""Project immutable knowledge artifacts into bounded, provenance-rich chat clips."""

from dataclasses import dataclass
from typing import Any

from podflow.extraction.challenge import is_browser_verification_text
from podflow.knowledge.document import ArtifactDocument, build_document
from podflow.schemas.knowledge_artifact import KnowledgeArtifactContent


@dataclass(frozen=True)
class EvidenceCitation:
    artifact_version_id: str
    artifact_title: str
    source_version_id: str
    source_title: str
    excerpt: str
    locators: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class EvidenceClip:
    id: str
    artifact_version_id: str
    artifact_title: str
    kind: str
    heading: str | None
    text: str
    citations: tuple[EvidenceCitation, ...]


def project_artifact(
    content: KnowledgeArtifactContent, version_id: str
) -> tuple[EvidenceClip, ...]:
    """Create stable clip IDs from artifact version and block order, preserving source links."""
    document: ArtifactDocument = build_document(content, version_id)
    clips = []
    for index, block in enumerate(document.blocks):
        citations = tuple(
            EvidenceCitation(
                artifact_version_id=version_id,
                artifact_title=document.title,
                source_version_id=str(reference.resource_version_id),
                source_title=reference.source_title,
                excerpt=reference.excerpt,
                locators=tuple(reference.locators),
            )
            for number in block.citation_numbers
            for reference in [document.citations[number - 1].reference]
        )
        if not citations or any(is_browser_verification_text(c.excerpt) for c in citations):
            continue
        clips.append(
            EvidenceClip(
                id=f"{version_id}:{index}",
                artifact_version_id=version_id,
                artifact_title=document.title,
                kind=block.kind,
                heading=block.heading,
                text=block.text,
                citations=citations,
            )
        )
    return tuple(clips)
