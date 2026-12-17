import uuid

from podflow.knowledge.markdown_export import render_markdown
from podflow.schemas.knowledge_artifact import (
    ArtifactReference,
    ArtifactStatement,
    KnowledgeArtifactContent,
)


def test_markdown_export_keeps_citations_and_pinned_source_versions():
    resource_id, version_id = uuid.uuid4(), uuid.uuid4()
    reference = ArtifactReference(
        passage_id="version:p0001:digest",
        resource_id=resource_id,
        resource_version_id=version_id,
        source_title="Original website",
        source_url="https://example.com/article",
        excerpt="The source supports this finding.\nA second evidence line.",
        locators=[{"kind": "page", "page": 3, "start": 10, "end": 58}],
    )
    content = KnowledgeArtifactContent(
        schema_version="1.0",
        title="Reusable knowledge",
        summary="A concise summary.",
        evidence_assessment="sufficient",
        sections=[],
        key_findings=[ArtifactStatement(
            text="A concrete finding.", references=[reference]
        )],
        relationships=[],
        open_questions=[],
        limitations=[],
        sources=[{
            "resource_id": str(resource_id),
            "resource_version_id": str(version_id),
            "version_number": 1,
            "title": "Original website",
            "url": "https://example.com/article",
        }],
    )

    markdown = render_markdown(content)

    assert "# Reusable knowledge" in markdown
    assert "A concrete finding. [1]" in markdown
    assert f"Version: `{version_id}`" in markdown
    assert "Location: page 3" in markdown
    assert "<https://example.com/article>" in markdown
    assert "> The source supports this finding.\n> A second evidence line." in markdown


def test_markdown_export_deduplicates_references():
    reference = ArtifactReference(
        passage_id="v:p0001:abc",
        resource_id=uuid.uuid4(),
        resource_version_id=uuid.uuid4(),
        source_title="Source",
        excerpt="Evidence.",
        locators=[{"kind": "lines", "start": 2, "end": 2}],
    )
    content = KnowledgeArtifactContent(
        schema_version="1.0",
        title="Artifact",
        summary="Summary.",
        evidence_assessment="sufficient",
        sections=[],
        key_findings=[
            ArtifactStatement(text="First.", references=[reference]),
            ArtifactStatement(text="Second.", references=[reference]),
        ],
        relationships=[],
        open_questions=[],
        limitations=[],
        sources=[],
    )

    markdown = render_markdown(content)

    assert markdown.count("### [1] Source") == 1
    assert "First. [1]" in markdown
    assert "Second. [1]" in markdown
    assert "Location: line 2" in markdown
