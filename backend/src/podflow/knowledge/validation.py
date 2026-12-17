"""Validate provider-selected evidence and attach immutable source provenance."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from podflow.extraction.passages import EvidencePassage
from podflow.schemas.knowledge_artifact import (
    ArtifactReference,
    ArtifactSection,
    ArtifactStatement,
    GeneratedKnowledge,
    KnowledgeArtifactContent,
)


class InvalidGeneratedArtifact(ValueError):
    """Provider output is malformed or cites evidence outside the pinned inputs."""


@dataclass(frozen=True)
class SourceSnapshot:
    resource_id: UUID
    resource_version_id: UUID
    version_number: int
    title: str
    source_url: str | None
    extracted_text: str
    source_metadata: dict[str, Any]
    passages: tuple[EvidencePassage, ...]


def _locator_exists(locator: dict[str, Any], source: SourceSnapshot) -> bool:
    kind = locator.get("kind")
    known = source.source_metadata.get("locators", [])
    if kind in {"page", "paragraph", "table_cell", "text_block"}:
        if not isinstance(known, list) or locator not in known:
            return False
    if kind == "page":
        if not isinstance(locator.get("page"), int) or locator["page"] < 1:
            return False
    elif kind == "lines":
        lines = source.extracted_text.splitlines()
        if not (1 <= locator.get("start", 0) <= locator.get("end", 0) <= len(lines)):
            return False
    elif kind in {"paragraph", "table_cell"}:
        if not all(isinstance(locator.get(name), int) and locator[name] > 0 for name in (
            ("block", "row", "cell") if kind == "table_cell" else ("block",)
        )):
            return False

    start, end = locator.get("start"), locator.get("end")
    if isinstance(start, int) and isinstance(end, int):
        if not 0 <= start <= end <= len(source.extracted_text):
            return False
        if start == end and kind not in {"table_cell", "lines"}:
            return False
        if kind != "lines" and kind not in {"character_range"}:
            if isinstance(known, list) and locator not in known:
                return False
    return kind in {"page", "lines", "paragraph", "table_cell", "text_block", "character_range"}


def _make_reference(
    passage_id: str, passages: dict[str, tuple[EvidencePassage, SourceSnapshot]]
) -> ArtifactReference:
    entry = passages.get(passage_id)
    if entry is None:
        raise InvalidGeneratedArtifact(
            "The generated artifact referenced evidence outside its inputs."
        )
    passage, source = entry
    locators = [dict(locator) for locator in passage.locators]
    if not locators or any(not _locator_exists(locator, source) for locator in locators):
        raise InvalidGeneratedArtifact(
            "A generated reference did not resolve to a saved source locator."
        )
    return ArtifactReference(
        passage_id=passage.id,
        resource_id=source.resource_id,
        resource_version_id=source.resource_version_id,
        source_title=source.title,
        source_url=source.source_url,
        excerpt=passage.text,
        locators=locators,
    )


def _materialize_references(
    groups, passages: dict[str, tuple[EvidencePassage, SourceSnapshot]]
) -> list[ArtifactReference]:
    result: list[ArtifactReference] = []
    seen: set[str] = set()
    for group in groups:
        for passage_id in group.passage_ids:
            if passage_id not in seen:
                result.append(_make_reference(passage_id, passages))
                seen.add(passage_id)
    if not result:
        raise InvalidGeneratedArtifact("Every generated knowledge statement requires a reference.")
    return result


def validate_generated_artifact(
    raw_json: str, sources: list[SourceSnapshot]
) -> KnowledgeArtifactContent:
    """Parse strict provider JSON and bind every reference to selected saved versions."""
    try:
        generated = GeneratedKnowledge.model_validate_json(raw_json)
    except (ValidationError, ValueError) as exc:
        raise InvalidGeneratedArtifact("The model returned an invalid knowledge artifact.") from exc

    passage_index = {
        passage.id: (passage, source)
        for source in sources
        for passage in source.passages
    }
    if not passage_index:
        raise InvalidGeneratedArtifact("The selected sources do not contain readable evidence.")

    try:
        sections = [
            ArtifactSection(
                heading=item.heading,
                content=item.content,
                references=_materialize_references(item.references, passage_index),
            )
            for item in generated.sections
        ]
        findings = [
            ArtifactStatement(
                text=item.text,
                references=_materialize_references(item.references, passage_index),
            )
            for item in generated.key_findings
        ]
        relationships = [
            ArtifactStatement(
                text=item.text,
                references=_materialize_references(item.references, passage_index),
            )
            for item in generated.relationships
        ]
    except ValidationError as exc:
        raise InvalidGeneratedArtifact(
            "The generated artifact contains an invalid reference."
        ) from exc

    if generated.evidence_assessment == "sufficient" and not (sections or findings):
        raise InvalidGeneratedArtifact("The model marked an empty artifact as sufficient.")
    if generated.evidence_assessment == "insufficient" and not generated.limitations:
        raise InvalidGeneratedArtifact("Insufficient evidence must be reported in limitations.")

    return KnowledgeArtifactContent(
        schema_version=generated.schema_version,
        title=generated.title,
        summary=generated.summary,
        evidence_assessment=generated.evidence_assessment,
        sections=sections,
        key_findings=findings,
        relationships=relationships,
        open_questions=generated.open_questions,
        limitations=generated.limitations,
        sources=[
            {
                "resource_id": str(source.resource_id),
                "resource_version_id": str(source.resource_version_id),
                "version_number": source.version_number,
                "title": source.title,
                "url": source.source_url,
            }
            for source in sources
        ],
    )
