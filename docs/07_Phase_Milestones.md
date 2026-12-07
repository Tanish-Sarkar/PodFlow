# PodFlow — Phase-wise Milestones

> **Status:** Current. The project target is 6–8 weeks with AI-assisted system design and development. Phase estimates should be set after the codebase audit and first POC; the target is a planning goal, not a guarantee that every future connector and polish item fits.

## Phase 0 — Audit and documentation

Inventory the current implementation, reconcile documents, finalize the
first domain/API contracts, and record what is implemented versus planned.

## Phase 1 — Foundation and source pipeline

Authentication, ownership, migrations, durable runs, YouTube/web/PDF
ingestion, normalization, chunks, embeddings, pgvector, and retrieval
evaluation.

## Phase 2 — Artifacts and exports

Automatic artifact generation, evidence/citations, versions, artifact
viewer, and Markdown/JSON/DOCX/PDF exports.

## Phase 3 — Presentation, sharing, and email

Structured website views, 24-hour share links, CSV/XLSX recipient import,
newsletter transformation, and audited email delivery.

## Phase 4 — Scoped chat and clients

Cited chat over attachable/swappable artifacts, responsive PWA behavior,
and Chrome extension submission to the same backend API.

## Phase 5 — Improvement loop and connectors

Preference profiles, consented feedback, model evaluation/release gates,
and the first prioritized third-party connector.

## Ongoing — Production readiness

Security, authorization tests, monitoring, backups/restore exercises,
rate limits, performance work, and deployment documentation continue
through every phase.

## Schedule rule

At the end of Phase 0, map the audited work to the 6–8 week target and
identify what belongs in the first complete release. Preserve the quality
gates for citations, ownership, and safe sharing; if time is short, defer
lower-priority connector breadth or polish rather than skipping those
gates.

## Core proof of concept

Before expanding into presentation, exports, email and connectors, evaluate
one YouTube source, one web page, one PDF, and a multi-source run through
normalization, chunking, embeddings, pgvector retrieval, structured generation,
and citation-aware artifact viewing and question answering. Use one embedding
model and retain source references through the pipeline.

Build a dataset of 10–20 sources with 5–10 questions per source, expected
evidence, and deliberately difficult questions. Measure recall@5, qualitative
precision, citation correctness, unsupported-claim rate, structured-output
validation rate, latency, and approximate cost per artifact. Proceed when
retrieval is useful, citations are traceable, outputs validate, failures are
recoverable, and retrieval materially improves grounding over prompting with
the whole source. These are proposed evaluation criteria, not measured results.
