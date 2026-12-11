"""Bounded DOCX-to-PDF conversion through a private Gotenberg service."""

import asyncio
import http.client
import uuid
from urllib.parse import urlsplit

MAX_DOCX_BYTES = 10 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
CONVERSION_TIMEOUT_SECONDS = 30
_CONVERSION_SLOTS = asyncio.Semaphore(1)


class PdfConversionError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def convert_docx_to_pdf(docx_bytes: bytes, service_url: str) -> bytes:
    if len(docx_bytes) > MAX_DOCX_BYTES:
        raise PdfConversionError("document_too_large")
    try:
        await asyncio.wait_for(_CONVERSION_SLOTS.acquire(), timeout=0.1)
    except TimeoutError:
        raise PdfConversionError("pdf_converter_busy") from None
    try:
        task = asyncio.create_task(asyncio.to_thread(_convert, docx_bytes, service_url))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            await task
            raise
    finally:
        _CONVERSION_SLOTS.release()


def _convert(docx_bytes: bytes, service_url: str) -> bytes:
    try:
        parsed = urlsplit(service_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.path not in {"", "/"} or parsed.query
                or parsed.fragment):
            raise ValueError("invalid service URL")
        boundary = f"podflow-{uuid.uuid4().hex}"
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; "
            'filename="artifact.docx"\r\n'
            "Content-Type: application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document\r\n\r\n"
        ).encode() + docx_bytes + f"\r\n--{boundary}--\r\n".encode()
        connection_type = (http.client.HTTPSConnection if parsed.scheme == "https"
                           else http.client.HTTPConnection)
        connection = connection_type(
            parsed.hostname, parsed.port, timeout=CONVERSION_TIMEOUT_SECONDS
        )
        try:
            connection.request("POST", "/forms/libreoffice/convert", body,
                               {"Content-Type": f"multipart/form-data; boundary={boundary}"})
            response = connection.getresponse()
            if response.status != 200:
                raise PdfConversionError("pdf_conversion_failed")
            result = response.read(MAX_PDF_BYTES + 1)
        finally:
            connection.close()
    except PdfConversionError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise PdfConversionError("pdf_converter_unavailable") from None
    if not result.startswith(b"%PDF-") or len(result) > MAX_PDF_BYTES:
        raise PdfConversionError("pdf_conversion_invalid_output")
    return result
