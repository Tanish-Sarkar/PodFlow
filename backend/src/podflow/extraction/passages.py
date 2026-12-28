"""Deterministic Markdown passages mapped to immutable extracted source text."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EvidencePassage:
    """A stable, source-version-scoped Markdown passage and its source locators."""

    id: str
    text: str
    locators: tuple[dict[str, Any], ...]


def _valid_locators(value: Any, text_length: int) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    locators = []
    for item in value:
        if not isinstance(item, dict):
            continue
        if item.get("kind") == "lines":
            continue
        start, end = item.get("start"), item.get("end")
        if (
            isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start <= end <= text_length
        ):
            locators.append(item)
    return locators


def _locators_for_range(locators: list[dict[str, Any]], start: int, end: int) -> tuple[dict, ...]:
    found = tuple(
        locator
        for locator in locators
        if locator["start"] < end and locator["end"] > start
    )
    if found:
        return found
    return ({"kind": "character_range", "start": start, "end": end},)


def _paragraph_ranges(text: str) -> list[tuple[int, int]]:
    """Keep Markdown blocks intact while joining wrapped source lines."""
    return [
        (match.start(), match.end())
        for match in re.finditer(r"\S[\s\S]*?(?=\n[ \t]*\n|\Z)", text)
        if match.group().strip()
    ]


def _docx_table_passages(
    text: str, locators: list[dict[str, Any]]
) -> tuple[list[tuple[int, int, str, tuple[dict, ...]]], set[int]]:
    by_block: dict[int, list[dict[str, Any]]] = {}
    for locator in locators:
        if locator.get("kind") == "table_cell" and isinstance(locator.get("block"), int):
            by_block.setdefault(locator["block"], []).append(locator)

    passages = []
    consumed: set[int] = set()
    for _, cells in by_block.items():
        rows: dict[int, list[dict[str, Any]]] = {}
        for cell in cells:
            row = cell.get("row")
            if isinstance(row, int):
                rows.setdefault(row, []).append(cell)
        if not rows:
            continue
        row_texts = []
        offsets = []
        for row_number in sorted(rows):
            ordered = sorted(rows[row_number], key=lambda cell: cell.get("cell", 0))
            values = [
                text[cell["start"] : cell["end"]].strip().replace("|", "\\|")
                for cell in ordered
            ]
            row_texts.append("| " + " | ".join(values) + " |")
            offsets.extend(ordered)
            if row_number == min(rows):
                row_texts.append("| " + " | ".join("---" for _ in values) + " |")
        start = min(item["start"] for item in offsets)
        end = max(item["end"] for item in offsets)
        passages.append((start, end, "\n".join(row_texts), tuple(offsets)))
        consumed.update(id(item) for item in cells)
    return passages, consumed


def group_evidence_passages(
    version_id: str, extracted_text: str, source_metadata: dict[str, Any] | None = None
) -> list[EvidencePassage]:
    """Convert saved extraction text to deterministic Markdown passages.

    PDF page and DOCX table/paragraph locators are carried through from extraction.
    Other formats use saved line locators when available, with character ranges as
    a fallback. Passage IDs are stable for the exact saved version and passage order.
    """
    if not extracted_text or not extracted_text.strip():
        return []
    metadata = source_metadata or {}
    source_locators = _valid_locators(metadata.get("locators"), len(extracted_text))
    has_line_locators = any(
        isinstance(item, dict) and item.get("kind") == "lines"
        for item in metadata.get("locators", [])
    ) if isinstance(metadata.get("locators", []), list) else False
    units: list[tuple[int, int, str, tuple[dict, ...]]] = []
    consumed: set[int] = set()

    if any(item.get("kind") == "table_cell" for item in source_locators):
        tables, consumed = _docx_table_passages(extracted_text, source_locators)
        units.extend(tables)

    text_blocks = [
        (locator["start"], locator["end"])
        for locator in source_locators if locator.get("kind") == "text_block"
    ]
    ranges = text_blocks or _paragraph_ranges(extracted_text)
    for start, end in ranges:
        supporting = _locators_for_range(source_locators, start, end)
        if has_line_locators and not source_locators:
            supporting = ({
                "kind": "lines",
                "start": extracted_text.count("\n", 0, start) + 1,
                "end": extracted_text.count("\n", 0, end) + 1,
            },)
        if any(id(locator) in consumed for locator in supporting):
            continue
        value = extracted_text[start:end].strip()
        # Markdown-aware whitespace cleanup; preserve headings, links, lists, and
        # code fences while joining ordinary hard-wrapped PDF lines.
        if not value.startswith("```"):
            value = re.sub(r"(?<!\n)\n(?!\n)(?!\s*[-*+>#|])", " ", value)
        units.append((start, end, value, supporting))

    units.sort(key=lambda item: (item[0], item[1]))
    passages = []
    for index, (_, _, value, locators) in enumerate(units, start=1):
        digest = hashlib.sha256(f"{version_id}:{index}:{value}".encode()).hexdigest()[:12]
        passage_id = f"{version_id}:p{index:04d}:{digest}"
        passages.append(EvidencePassage(passage_id, value, locators))
    return passages


def passages_as_markdown(title: str, version_id: str, passages: list[EvidencePassage]) -> str:
    """Render one source version as a Markdown document for model input."""
    blocks = [f"# {title.strip() or 'Untitled source'}", f"Source version: `{version_id}`"]
    for passage in passages:
        pages = sorted({
            locator["page"] for locator in passage.locators
            if isinstance(locator.get("page"), int)
        })
        if pages:
            blocks.append(f"## Page {', '.join(str(page) for page in pages)}")
        blocks.append(f"<!-- evidence:{passage.id} -->\n{passage.text}")
    return "\n\n".join(blocks)
