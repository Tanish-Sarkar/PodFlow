"""Render one immutable knowledge artifact version as cited Markdown."""

from itertools import groupby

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
    headings = {
        "finding": "Key findings",
        "section": "Detailed knowledge",
        "relationship": "Relationships",
        "open_question": "Open questions",
        "limitation": "Limitations",
    }
    blocks = [
        f"# {document.title}",
        document.summary,
        f"Evidence assessment: **{document.evidence_assessment}**",
    ]
    for kind, items in groupby(document.blocks, key=lambda block: block.kind):
        heading = f"## {headings[kind]}"
        if kind == "section":
            blocks.append(heading)
            for item in items:
                markers = " ".join(f"[{number}]" for number in item.citation_numbers)
                blocks.append(f"### {item.heading}\n\n{item.text} {markers}")
        else:
            lines = []
            for item in items:
                line = f"- {item.text}"
                if item.citation_numbers:
                    line += " " + " ".join(f"[{number}]" for number in item.citation_numbers)
                lines.append(line)
            blocks.append(heading + "\n\n" + "\n".join(lines))
    if document.citations:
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
