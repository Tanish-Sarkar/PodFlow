"""Bounded LibreOffice conversion from rendered DOCX to PDF."""

import asyncio
import os
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

MAX_DOCX_BYTES = 10 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
CONVERSION_TIMEOUT_SECONDS = 30
_CONVERSION_SLOTS = asyncio.Semaphore(1)


class PdfConversionError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def convert_docx_to_pdf(docx_bytes: bytes, executable: str = "soffice") -> bytes:
    """Convert controlled DOCX bytes; isolate each process and cap time and size."""
    if len(docx_bytes) > MAX_DOCX_BYTES:
        raise PdfConversionError("document_too_large")
    try:
        await asyncio.wait_for(_CONVERSION_SLOTS.acquire(), timeout=0.1)
    except TimeoutError:
        raise PdfConversionError("pdf_converter_busy") from None
    try:
        task = asyncio.create_task(asyncio.to_thread(_convert, docx_bytes, executable))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            # The thread and child process must finish before the slot is released.
            await task
            raise
    finally:
        _CONVERSION_SLOTS.release()


def _convert(docx_bytes: bytes, executable: str) -> bytes:
    resolved = shutil.which(executable)
    if resolved is None:
        raise PdfConversionError("pdf_converter_unavailable")
    with tempfile.TemporaryDirectory(prefix="podflow-pdf-") as directory:
        root = Path(directory)
        source = root / "artifact.docx"
        source.write_bytes(docx_bytes)
        output_dir = root / "output"
        output_dir.mkdir()
        profile = (root / "profile").as_uri()
        command = [
            resolved, "--headless", "--nologo", "--nodefault", "--nolockcheck",
            "--norestore", f"-env:UserInstallation={profile}", "--convert-to", "pdf",
            "--outdir", str(output_dir), str(source),
        ]
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, shell=False,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            start_new_session=os.name != "nt",
        )
        try:
            process.wait(timeout=CONVERSION_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, check=False, shell=False)
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise PdfConversionError("pdf_conversion_timeout") from None
        if process.returncode != 0:
            raise PdfConversionError("pdf_conversion_failed")
        pdf = output_dir / "artifact.pdf"
        try:
            if pdf.stat().st_size > MAX_PDF_BYTES:
                raise PdfConversionError("pdf_conversion_invalid_output")
            result = pdf.read_bytes()
        except OSError:
            raise PdfConversionError("pdf_conversion_failed") from None
        if not result.startswith(b"%PDF-") or len(result) > MAX_PDF_BYTES:
            raise PdfConversionError("pdf_conversion_invalid_output")
        return result
