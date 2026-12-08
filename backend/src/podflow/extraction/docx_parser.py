"""Bounded extraction of Word document body blocks."""

import io
import json
import zipfile

from docx import Document
from docx.document import Document as DocumentObject
from docx.table import Table
from docx.text.paragraph import Paragraph

from podflow.extraction.service import MAX_TEXT_BYTES, ExtractionError

MAX_ZIP_ENTRIES = 1000
MAX_EXPANDED_BYTES = 20 * 1024 * 1024
MAX_LOCATOR_BYTES = 24 * 1024
MAX_TABLE_COLUMNS = 256
MAX_TABLE_ROWS = 10_000


def extract_docx(body: bytes) -> tuple[str, list[dict], bool]:
    """Return body paragraphs and table cells with stable code-point offsets."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ZIP_ENTRIES or sum(
                item.file_size for item in entries
            ) > MAX_EXPANDED_BYTES:
                raise ExtractionError("document_too_large")
        document: DocumentObject = Document(io.BytesIO(body))
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("invalid_document") from exc

    parts: list[str] = []
    locators: list[dict] = []
    byte_count = 0
    char_count = 0
    locator_bytes = 0
    truncated = False

    def append(value: str, locator: dict) -> bool:
        nonlocal byte_count, char_count, locator_bytes, truncated
        if not value:
            return True
        separator = "\n\n" if parts else ""
        start = char_count + len(separator)
        entry = {**locator, "start": start, "end": start + len(value)}
        entry_bytes = len(json.dumps(entry, ensure_ascii=False).encode("utf-8")) + 1
        size = len((separator + value).encode("utf-8"))
        if byte_count + size > MAX_TEXT_BYTES or locator_bytes + entry_bytes > MAX_LOCATOR_BYTES:
            truncated = True
            return False
        parts.append(separator + value)
        locators.append(entry)
        byte_count += size
        char_count = entry["end"]
        locator_bytes += entry_bytes
        return True

    for index, block in enumerate(document.iter_inner_content(), 1):
        if isinstance(block, Paragraph):
            style = block.style.name if block.style else ""
            if not append(block.text, {"kind": "paragraph", "block": index, "style": style}):
                break
        elif isinstance(block, Table):
            if len(block.rows) > MAX_TABLE_ROWS:
                raise ExtractionError("document_too_large")
            for row_index, row in enumerate(block.rows, 1):
                # row.cells expands merged cells, so bound declared spans first.
                if sum(cell.grid_span for cell in row._tr.tc_lst) > MAX_TABLE_COLUMNS:
                    raise ExtractionError("document_too_large")
                for cell_index, cell in enumerate(row.cells, 1):
                    if not append(cell.text, {
                        "kind": "table_cell", "block": index, "row": row_index,
                        "cell": cell_index,
                    }):
                        break
                if truncated:
                    break
            if truncated:
                break
    content = "".join(parts)
    if not content.strip():
        raise ExtractionError("document_too_large" if truncated else "no_readable_text")
    return content, locators, truncated
