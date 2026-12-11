import json
import uuid

import pytest

from podflow.extraction.passages import group_evidence_passages
from podflow.knowledge.validation import (
    InvalidGeneratedArtifact,
    SourceSnapshot,
    validate_generated_artifact,
)


def source(text: str, title: str = "Source") -> SourceSnapshot:
    resource_id, version_id = uuid.uuid4(), uuid.uuid4()
    metadata = {"locators": [{"kind": "page", "page": 1, "start": 0, "end": len(text)}]}
    return SourceSnapshot(
        resource_id=resource_id,
        resource_version_id=version_id,
        version_number=1,
        title=title,
        source_url="https://example.com/source",
        extracted_text=text,
        source_metadata=metadata,
        passages=tuple(group_evidence_passages(str(version_id), text, metadata)),
    )


def output(*passage_ids: str, **overrides) -> str:
    value = {
        "schema_version": "1.0",
        "title": "Evidence based brief",
        "summary": "A concise summary.",
        "evidence_assessment": "sufficient",
        "sections": [],
        "key_findings": [{
            "text": "A supported finding.",
            "references": [{"passage_ids": list(passage_ids)}],
        }],
        "relationships": [],
        "open_questions": [],
        "limitations": [],
    }
    value.update(overrides)
    return json.dumps(value)


def test_materializes_two_sources_to_exact_pinned_versions_and_locators():
    first = source("The first source establishes the cost.", "Costs")
    second = source("The second source establishes the schedule.", "Schedule")
    result = validate_generated_artifact(
        output(first.passages[0].id, second.passages[0].id), [first, second]
    )

    references = result.key_findings[0].references
    assert {item.resource_version_id for item in references} == {
        first.resource_version_id, second.resource_version_id
    }
    assert [item.locators[0]["page"] for item in references] == [1, 1]
    assert [item.excerpt for item in references] == [
        "The first source establishes the cost.",
        "The second source establishes the schedule.",
    ]


def test_rejects_passage_id_not_in_selected_source_versions():
    selected = source("Selected source evidence.")
    with pytest.raises(InvalidGeneratedArtifact, match="outside its inputs"):
        validate_generated_artifact(output("unselected-version:p0001:bad"), [selected])


def test_rejects_malformed_or_unlocated_provider_output():
    selected = source("Saved page evidence.")
    with pytest.raises(InvalidGeneratedArtifact, match="invalid knowledge artifact"):
        validate_generated_artifact("not json", [selected])

    altered = selected.passages[0]
    selected = SourceSnapshot(
        **{
            **selected.__dict__,
            "passages": (
                altered.__class__(
                    altered.id, altered.text, ({"kind": "page", "page": 9},)
                ),
            ),
        }
    )
    with pytest.raises(InvalidGeneratedArtifact, match="saved source locator"):
        validate_generated_artifact(output(selected.passages[0].id), [selected])


def test_insufficient_evidence_is_explicit_in_the_saved_artifact():
    selected = source("Sparse source evidence.")
    result = validate_generated_artifact(
        output(
            selected.passages[0].id,
            evidence_assessment="insufficient",
            limitations=["The selected text does not answer every topic."],
        ),
        [selected],
    )

    assert result.evidence_assessment == "insufficient"
    assert result.limitations


def test_markdown_line_locator_can_resolve_a_single_line_range():
    text = "One exact evidence line."
    resource_id, version_id = uuid.uuid4(), uuid.uuid4()
    metadata = {"locators": [{"kind": "lines", "start": 1, "end": 1}]}
    selected = SourceSnapshot(
        resource_id=resource_id,
        resource_version_id=version_id,
        version_number=1,
        title="Markdown note",
        source_url=None,
        extracted_text=text,
        source_metadata=metadata,
        passages=tuple(group_evidence_passages(str(version_id), text, metadata)),
    )

    result = validate_generated_artifact(output(selected.passages[0].id), [selected])

    assert result.key_findings[0].references[0].locators == [
        {"kind": "lines", "start": 1, "end": 1}
    ]
