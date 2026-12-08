import io

import pytest
from pypdf import PdfWriter
from pypdf.errors import LimitReachedError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from podflow.extraction import pdf_parser
from podflow.extraction.service import ExtractionError


def pdf_bytes(texts):
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for value in texts:
        page = writer.add_blank_page(width=300, height=300)
        if value is None:
            continue
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 200 Td ({value}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_text_pages_preserve_page_numbers_and_flag_textless_pages():
    text, locators, textless, truncated = pdf_parser.extract_pdf(
        pdf_bytes(["First page", None, "Third page"])
    )
    assert not truncated
    assert textless == [2]
    assert [locator["page"] for locator in locators] == [1, 3]
    assert text[locators[0]["start"]:locators[0]["end"]].strip() == "First page"
    assert text[locators[1]["start"]:locators[1]["end"]].strip() == "Third page"


def test_empty_pdf_is_flagged_for_ocr_review():
    with pytest.raises(ExtractionError, match="no_text_layer"):
        pdf_parser.extract_pdf(pdf_bytes([None]))


def test_invalid_and_encrypted_pdfs_fail_clearly():
    with pytest.raises(ExtractionError, match="invalid_pdf"):
        pdf_parser.extract_pdf(b"%PDF-not-valid")
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("password")
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(ExtractionError, match="encrypted_pdf"):
        pdf_parser.extract_pdf(output.getvalue())


def test_page_count_is_limited(monkeypatch):
    monkeypatch.setattr(pdf_parser, "MAX_PAGES", 1)
    with pytest.raises(ExtractionError, match="document_too_large|invalid_pdf"):
        pdf_parser.extract_pdf(pdf_bytes(["One", "Two"]))


def test_parser_limit_failure_is_reported_as_document_too_large(monkeypatch):
    def fail(*args, **kwargs):
        raise LimitReachedError("limit exceeded")

    monkeypatch.setattr(pdf_parser, "PdfReader", fail)
    with pytest.raises(ExtractionError, match="document_too_large"):
        pdf_parser.extract_pdf(b"%PDF-example")
