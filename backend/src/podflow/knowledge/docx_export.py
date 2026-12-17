"""Native Word rendering for a saved knowledge artifact document."""

import io
from urllib.parse import urlsplit

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from podflow.knowledge.document import ArtifactDocument


def render_docx(document: ArtifactDocument) -> bytes:
    """Render controlled text and numbered citations into a .docx document."""
    word = Document()
    section = word.sections[0]
    section.top_margin = Inches(0.7)
    section.bottom_margin = Inches(0.7)
    section.left_margin = Inches(0.8)
    section.right_margin = Inches(0.8)
    normal = word.styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    word.styles["Title"].font.color.rgb = RGBColor(31, 48, 67)
    word.add_heading(document.title, 0)
    word.add_paragraph(document.summary)
    word.add_paragraph(f"Evidence assessment: {document.evidence_assessment}")

    last_kind = None
    for block in document.blocks:
        if block.kind == "finding" and last_kind != "finding":
            word.add_heading("Key findings", level=1)
        if block.kind == "section":
            word.add_heading(block.heading or "Knowledge", level=1)
            word.add_paragraph(block.text + _citation_suffix(block.citation_numbers))
        elif block.kind == "finding":
            para = word.add_paragraph(style="List Bullet")
            para.add_run(block.text + _citation_suffix(block.citation_numbers))
        elif block.kind == "relationship":
            if last_kind != "relationship":
                word.add_heading("Relationships", level=1)
            word.add_paragraph(
                block.text + _citation_suffix(block.citation_numbers), style="List Bullet"
            )
        elif block.kind in {"open_question", "limitation"}:
            heading = "Open questions" if block.kind == "open_question" else "Limitations"
            if last_kind != block.kind:
                word.add_heading(heading, level=1)
            word.add_paragraph(block.text, style="List Bullet")
        last_kind = block.kind

    if document.citations:
        word.add_heading("Source references", level=1)
        for citation in document.citations:
            reference = citation.reference
            paragraph = word.add_paragraph()
            paragraph.paragraph_format.keep_together = True
            paragraph.add_run(f"[{citation.number}] {reference.source_title}").bold = True
            if reference.source_url:
                url = reference.source_url
                try:
                    parsed = urlsplit(url)
                    safe = parsed.scheme in {"http", "https"} and bool(parsed.hostname)
                except ValueError:
                    safe = False
                if safe:
                    paragraph.add_run(" — ")
                    _add_hyperlink(paragraph, url)
            locations = ", ".join(_locator_text(item) for item in reference.locators)
            paragraph.add_run(
                f"\nSource version: {reference.resource_version_id}\nLocation: {locations}"
            )
            quote = word.add_paragraph(style="Quote")
            quote.add_run(reference.excerpt)

    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    footer.add_run("PodFlow knowledge artifact")
    output = io.BytesIO()
    word.save(output)
    return output.getvalue()


def _citation_suffix(numbers: tuple[int, ...]) -> str:
    return " " + " ".join(f"[{number}]" for number in numbers) if numbers else ""


def _add_hyperlink(paragraph, url: str) -> None:
    relationship = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = url
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _locator_text(locator: dict) -> str:
    kind = locator.get("kind")
    if kind == "page":
        return f"page {locator.get('page')}"
    if kind == "lines":
        return f"lines {locator.get('start')}–{locator.get('end')}"
    if kind == "paragraph":
        return f"paragraph {locator.get('block')}"
    if kind == "table_cell":
        return f"table {locator.get('block')}, row {locator.get('row')}, cell {locator.get('cell')}"
    if kind == "character_range":
        return f"characters {locator.get('start')}–{locator.get('end')}"
    return f"{kind or 'location'}"
