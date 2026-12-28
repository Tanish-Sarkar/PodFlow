# PodFlow

PodFlow is a knowledge workspace that turns saved resources into reusable, versioned, evidence-linked knowledge artifacts. The repository includes authenticated resource and artifact workflows, private artifact-scoped chat, retrieval over saved artifact evidence, and a public marketing site.

## Current repository status

- **Implemented:** Next.js dashboard and FastAPI workflows for authenticated resources, extraction, versioned knowledge artifacts, private conversations with multiple pinned artifact versions, hybrid evidence retrieval, cited answers, and artifact exports/shares.

The dashboard Home shows up to three recently opened or created artifacts. Recent activity is stored per account in the current browser. Use **Artifacts** in the dashboard navigation to browse and manage the complete saved library. Chat actions allow renaming and confirmed deletion of a conversation and its messages while preserving saved artifacts.
- **Implemented for chat:** artifact evidence embeddings are persisted in a versioned cache and reused for hybrid retrieval. Chat uses bounded retrieval retries and can search the pinned artifact saved sources or safely fetch linked webpages when evidence is weak. Global vector search, direct resource attachments, public chat links, and connectors remain out of scope. Presentation and newsletter capabilities remain separate work.
- **Database deployment:** the repository contains Alembic migrations, but the configured remote database has not been migrated as part of this work.

See [Application Implementation](APPLICATION_IMPLEMENTATION.md) for the current end-to-end architecture, API flow, model configuration, operational limits, and verification notes. The intended broader product and architecture are described separately in [the master specification](docs/00_PodFlow_V2_Master_Specification.md).

## Stack

**Present in code:** Next.js 16 / React / TypeScript / Tailwind / Bun; Python 3.13 / FastAPI / SQLAlchemy / Alembic / `uv`; PostgreSQL configuration; pytest, Ruff, Playwright, and axe-core.

**Planned, not integrated yet:** Supabase Auth and Storage clients, Google OAuth, an open-weight model runtime, workflow orchestration, and deployment services. pgvector support is present in the database schema; the embedding model/dimension and vector index remain undecided. See the [database setup guide](docs/19_Database_Schema_and_Migrations.md) before migrating a database.

## Local development

Prerequisites: Python 3.13, `uv`, Bun 1.4.2, and Node.js supported by the pinned Next.js version.

From the repository root, create the backend environment file if needed:

```powershell
Copy-Item backend/.env.example backend/.env
```

Use local placeholder values only; do not put server secrets in a frontend env file. The frontend needs no env file for local development. `NEXT_PUBLIC_SITE_URL` is optional locally and must be set to the real canonical origin for production builds.

Backend (from `backend/`):

```powershell
uv sync --all-extras --locked
uv run ruff check .
uv run pytest
uv run alembic -c alembic.ini heads
uv run uvicorn podflow.api.app:create_app --factory --reload --loop podflow.api.server:loop_factory
```

Use the same `--loop podflow.api.server:loop_factory` option when starting without
`--reload`. It selects a Windows event loop compatible with psycopg; on other
platforms Uvicorn chooses its usual loop.

Frontend (from `frontend/`):

```powershell
bun install --frozen-lockfile
bun run dev
```

Before review, run `bun run lint`, `bun run typecheck`, and `bun run build`. For browser checks, install Playwright Chromium once with `bunx playwright install chromium`, then run `bun run test:e2e`. On Windows, installed Edge can be used with `$env:PW_CHANNEL="msedge"; bun run test:e2e`.

## Documentation and agent skills

Start at [the documentation index](docs/README.md), which identifies the source of truth for product vision, current implementation, API/schema planning, and procedures. Reusable engineering instructions are indexed in [engineering skills](.agents/skills/README.md).

Chat evidence support uses the configurable `CHAT_EVIDENCE_THRESHOLD` rubric (default `0.7`, range `0` to `1`); the score is not a probability. Retrieval logs contain the path, scores, retry count, and fallback outcome, without question or source text. Source fallback searches saved extraction text and makes at most two safe live webpage fetches; live citations are labelled. The model-based support assessment can still make mistakes.

For generic overview questions such as “what is in the resource?”, chat samples cited
passages across the attached scope instead of relying on keyword matches. Overviews cover
the selected passages and may be partial; specific questions still use ranked retrieval.
Saved extracted source text is also searched directly. See the [chat evaluation report](docs/chat-retrieval-evaluation.md) for the optional local judge and its current limitations.

Known browser-verification pages are rejected during web extraction and filtered
from saved chat evidence. Sources also flags matching legacy extractions as
unusable. To replace one, upload an accessible copy, extract it, create a research
brief, then replace the old attachment in chat and save the attachment changes.
