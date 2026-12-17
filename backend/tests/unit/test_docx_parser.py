import io

import pytest
from docx import Document

from podflow.extraction import docx_parser
from podflow.extraction.service import ExtractionError


def document_bytes():
    document = Document()
    document.add_heading("Research", level=1)
    document.add_paragraph("First paragraph")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Left"
    table.cell(0, 1).text = "Right"
    document.add_paragraph("Final paragraph")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_extracts_paragraphs_and_table_cells_in_document_order():
    result, locators, truncated = docx_parser.extract_docx(document_bytes())
    assert not truncated
    assert result == "Research\n\nFirst paragraph\n\nLeft\n\nRight\n\nFinal paragraph"
    assert [locator["kind"] for locator in locators] == [
        "paragraph", "paragraph", "table_cell", "table_cell", "paragraph",
    ]
    assert locators[0]["style"] == "Heading 1"
    assert (locators[2]["row"], locators[2]["cell"]) == (1, 1)
    for locator in locators:
        assert result[locator["start"]:locator["end"]]


def test_corrupt_docx_has_explicit_failure():
    with pytest.raises(ExtractionError, match="invalid_document"):
        docx_parser.extract_docx(b"PK\x03\x04broken")


def test_docx_expansion_is_bounded(monkeypatch):
    monkeypatch.setattr(docx_parser, "MAX_EXPANDED_BYTES", 10)
    with pytest.raises(ExtractionError, match="document_too_large"):
        docx_parser.extract_docx(document_bytes())


def test_docx_truncates_at_a_complete_block(monkeypatch):
    monkeypatch.setattr(docx_parser, "MAX_TEXT_BYTES", 10)
    result, locators, truncated = docx_parser.extract_docx(document_bytes())
    assert result == "Research"
    assert len(locators) == 1 and truncated


def test_docx_limits_table_grid_expansion(monkeypatch):
    monkeypatch.setattr(docx_parser, "MAX_TABLE_COLUMNS", 1)
    with pytest.raises(ExtractionError, match="document_too_large"):
        docx_parser.extract_docx(document_bytes())
