import asyncio

import pytest

from podflow.knowledge.pdf_export import PdfConversionError, convert_docx_to_pdf


def test_missing_converter_returns_safe_failure():
    with pytest.raises(PdfConversionError, match="pdf_converter_unavailable"):
        asyncio.run(convert_docx_to_pdf(b"test", "http://127.0.0.1:1"))


def test_large_document_rejected_before_conversion():
    with pytest.raises(PdfConversionError, match="document_too_large"):
        asyncio.run(convert_docx_to_pdf(b"x" * (10 * 1024 * 1024 + 1), "http://127.0.0.1:1"))
