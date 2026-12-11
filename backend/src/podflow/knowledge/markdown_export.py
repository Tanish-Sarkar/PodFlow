"""Render one immutable knowledge artifact version as cited Markdown."""

from podflow.knowledge.document import build_document
from podflow.schemas.knowledge_artifact import (
    ArtifactReference,
    KnowledgeArtifactContent,
)


def _locator_text(reference: ArtifactReference) -> str:
    parts = []
    for locator in reference.locators:
        kind = locator.get("kind")
        if kind == "page":
            parts.append(f"page {locator['page']}")
        elif kind == "lines":
            start, end = locator["start"], locator["end"]
            parts.append(f"line {start}" if start == end else f"lines {start}–{end}")
        elif kind == "paragraph":
            parts.append(f"paragraph {locator['block']}")
        elif kind == "table_cell":
            parts.append(
                f"table {locator['block']}, row {locator['row']}, cell {locator['cell']}"
            )
        elif kind == "text_block":
            parts.append(f"text block {locator.get('ordinal', '?')}")
        elif kind == "character_range":
            parts.append(f"characters {locator['start']}–{locator['end']}")
    return ", ".join(dict.fromkeys(parts)) or "location unavailable"


def render_markdown(content: KnowledgeArtifactContent) -> str:
    """Export the structured artifact and exact references without re-generating content."""
    document = build_document(content)
    references = {item.reference.passage_id: item for item in document.citations}

    def markers(items: list[ArtifactReference]) -> str:
        ids = []
        for item in items:
            ids.append(f"[{references[item.passage_id].number}]")
        return " ".join(dict.fromkeys(ids))

    blocks = [
        f"# {content.title}",
        content.summary,
        f"Evidence assessment: **{content.evidence_assessment}**",
    ]
    if content.key_findings:
        blocks.append("## Key findings\n\n" + "\n".join(
            f"- {item.text} {markers(item.references)}" for item in content.key_findings
        ))
    if content.sections:
        blocks.append("## Detailed knowledge")
        for section in content.sections:
            blocks.append(
                f"### {section.heading}\n\n{section.content} {markers(section.references)}"
            )
    if content.relationships:
        blocks.append("## Relationships\n\n" + "\n".join(
            f"- {item.text} {markers(item.references)}" for item in content.relationships
        ))
    if content.open_questions:
        blocks.append("## Open questions\n\n" + "\n".join(
            f"- {item}" for item in content.open_questions
        ))
    if content.limitations:
        blocks.append("## Limitations\n\n" + "\n".join(
            f"- {item}" for item in content.limitations
        ))
    if references:
        source_blocks = []
        for citation in document.citations:
            index, reference = citation.number, citation.reference
            source_link = (
                f" — <{reference.source_url}>" if reference.source_url else ""
            )
            source_blocks.append(
                f"### [{index}] {reference.source_title}{source_link}\n\n"
                f"Version: `{reference.resource_version_id}`  \n"
                f"Location: {_locator_text(reference)}\n\n"
                f"> {reference.excerpt.replace(chr(10), chr(10) + '> ')}"
            )
        blocks.append("## Source references\n\n" + "\n\n".join(source_blocks))
    return "\n\n".join(blocks).rstrip() + "\n"
