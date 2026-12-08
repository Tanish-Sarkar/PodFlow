"""Bounded extraction of text-layer PDF pages."""

import io

from pypdf import PdfReader, apply_configuration
from pypdf.errors import LimitReachedError

from podflow.extraction.service import MAX_TEXT_BYTES, ExtractionError

MAX_PAGES = 100
MAX_STREAM_BYTES = 1024 * 1024


def extract_pdf(body: bytes) -> tuple[str, list[dict], list[int], bool]:
    """Return text with one-based page locators and pages needing review."""
    parts: list[str] = []
    locators: list[dict] = []
    textless_pages: list[int] = []
    byte_count = 0
    char_count = 0
    truncated = False
    try:
        with apply_configuration(
            maximum_declared_stream_length=MAX_STREAM_BYTES,
            array_based_stream_maximum_output_length=MAX_STREAM_BYTES,
            zlib_maximum_output_length=MAX_STREAM_BYTES,
            lzw_maximum_output_length=MAX_STREAM_BYTES,
            run_length_maximum_output_length=MAX_STREAM_BYTES,
            brotli_maximum_output_length=MAX_STREAM_BYTES,
            jbig2_maximum_output_length=MAX_STREAM_BYTES,
            stream_decoding_work_maximum_length=4 * MAX_STREAM_BYTES,
            stream_parsing_work_maximum_count=100_000,
            page_tree_maximum_entries=1000,
            page_tree_maximum_page_entries=MAX_PAGES + 1,
            page_tree_maximum_depth=50,
            xform_maximum_invocations_per_extraction=100,
        ):
            reader = PdfReader(
                io.BytesIO(body), root_object_recovery_limit=1000,
                xref_stream_maximum_entries=100_000, xref_rebuild_maximum_entries=100_000,
            )
            if reader.is_encrypted:
                raise ExtractionError("encrypted_pdf")
            if len(reader.pages) > MAX_PAGES:
                raise ExtractionError("document_too_large")
            for page_number, page in enumerate(reader.pages, 1):
                content = page.extract_text() or ""
                if not content.strip():
                    textless_pages.append(page_number)
                    continue
                separator = "\n\n" if parts else ""
                size = len((separator + content).encode("utf-8"))
                if byte_count + size > MAX_TEXT_BYTES:
                    truncated = True
                    break
                start = char_count + len(separator)
                parts.append(separator + content)
                char_count = start + len(content)
                byte_count += size
                locators.append({"kind": "page", "page": page_number, "start": start,
                                 "end": char_count})
    except ExtractionError:
        raise
    except LimitReachedError as exc:
        raise ExtractionError("document_too_large") from exc
    except Exception as exc:
        raise ExtractionError("invalid_pdf") from exc
    if not parts:
        raise ExtractionError("document_too_large" if truncated else "no_text_layer")
    return "".join(parts), locators, textless_pages, truncated
