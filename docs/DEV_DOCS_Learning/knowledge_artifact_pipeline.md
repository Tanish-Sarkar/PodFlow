# PodFlow knowledge artifact: how the pipeline works

This note describes the implemented first version: selected registered resources become one reusable, versioned knowledge artifact whose citations resolve to the exact extracted source versions used.

![Hand-drawn flow from registered sources through extraction, Markdown evidence passages, validated artifact publication, and exports](./knowledge_artifact_pipeline.png)

## The flow

1. **Select registered resources.** The dashboard submits resource IDs and an idempotency key to `POST /api/v1/knowledge/runs`. The backend checks ownership and successful extraction, then pins each resource's current `ResourceVersion` on the processing run. Later re-extraction does not replace those inputs.
2. **Read saved extraction, not the live source.** HTML, text/Markdown, DOCX, and text-layer PDF have already been extracted and saved. Their version records retain extracted text and parser/provenance metadata, including page, paragraph, table-cell, or text-block locators where the extractor provides them. Scanned-page OCR and image/equation understanding are not part of this pipeline.
3. **Group evidence and render Markdown for the model.** The backend groups saved text into deterministic passages. DOCX table cells are reassembled into Markdown table rows; paragraph boundaries and supported locators are preserved. Each passage receives a stable ID scoped to its source version. Per-source Markdown is rendered in memory for the prompt; this implementation does **not** persist a separate Markdown file for every resource.
4. **Generate structured knowledge on the backend.** The configured Groq chat-completions adapter receives the passage Markdown as untrusted evidence and requests strict JSON matching the versioned Pydantic contract `GeneratedKnowledge` (`schema_version: "1.0"`). The prompt asks the model to preserve useful detail, omit unsupported claims, retain disagreements, and explicitly report insufficient evidence.
5. **Validate and bind references.** Every model citation must name an input passage ID. PodFlow resolves it to the pinned resource and version, saves the excerpt and original source URL, and validates available locators against extraction metadata/text. Invalid JSON, unknown citations, or invalid locators fail the run.
6. **Publish atomically.** One database transaction creates the artifact, its first immutable version, the source-version provenance rows, and marks the run successful. If publication fails, the transaction rolls back instead of leaving a partial artifact. Repeating a completed request with the same owner and idempotency key returns the existing result.
7. **Read or render the saved version.** The dashboard can reopen the artifact. Markdown and DOCX exports are rendered from the same saved content; PDF converts that DOCX through Gotenberg. The HTML view uses a saved document snapshot; optional public links expire after 24 hours and can be revoked.

## What the artifact contains

The persisted JSON content contract has a schema version, title, summary, evidence assessment (`sufficient` or `insufficient`), sections, key findings, relationships, open questions, limitations, and a list of the exact source versions. Each substantive section, finding, and relationship has one or more resolved references containing the source resource ID, source-version ID, title, original URL when available, evidence excerpt, passage ID, and available locator metadata.

The JSON is the canonical saved artifact. Markdown, Word, PDF, and the HTML document are renderings of that version, not separate generations of the knowledge. Later export or share operations therefore do not silently change which evidence supports a claim.

## Example with two sources

Imagine a user selects a text-layer PDF and a DOCX. PodFlow pins versions `pdf-v3` and `docx-v2`, then sends grouped passages such as `pdf-v3:p0004:…` (page 3) and `docx-v2:p0011:…` (table row). A finding can cite both passage IDs. Validation stores two references, each resolving to its own original resource, pinned version, excerpt, and locator. A later upload that creates `pdf-v4` does not change the existing artifact or its citations.

## Important boundaries

- Extracted text and provenance are saved as resource versions; the intermediate Markdown prompt representation is currently ephemeral.
- PDF extraction reads a text layer only. Scans, embedded image meaning, and equation recognition are not inferred.
- HTML extraction captures readable page text; it does not guarantee interactive tab content or visually rendered content is available.
- Citation validation proves a reference resolves to selected evidence and a real locator. It cannot independently prove that the model's wording is entailed by that evidence; the experiment/evaluation work remains useful for measuring evidence quality.
- Source content is treated as untrusted prompt input. Provider errors are reduced to safe codes; prompts and source text are not logged.

## Code map

- Extraction orchestration and saved metadata: [`backend/src/podflow/extraction/orchestration.py`](../../backend/src/podflow/extraction/orchestration.py)
- PDF and HTML extraction: [`pdf_parser.py`](../../backend/src/podflow/extraction/pdf_parser.py), [`html_parser.py`](../../backend/src/podflow/extraction/html_parser.py)
- Grouped evidence and Markdown prompt rendering: [`passages.py`](../../backend/src/podflow/extraction/passages.py)
- Generation, provider adapter, and citation validation: [`generation.py`](../../backend/src/podflow/knowledge/generation.py), [`provider.py`](../../backend/src/podflow/knowledge/provider.py), [`validation.py`](../../backend/src/podflow/knowledge/validation.py)
- Run pinning, retries, idempotency, and atomic publication: [`runs.py`](../../backend/src/podflow/knowledge/runs.py)
- Versioned artifact contract and shared document render model: [`knowledge_artifact.py`](../../backend/src/podflow/schemas/knowledge_artifact.py), [`document.py`](../../backend/src/podflow/knowledge/document.py)
- Export and sharing routes: [`knowledge_exports.py`](../../backend/src/podflow/api/v1/knowledge_exports.py), [`workflows.py`](../../backend/src/podflow/api/v1/workflows.py)
