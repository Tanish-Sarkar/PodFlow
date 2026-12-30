# PodFlow

**Turn sources into reusable knowledge, then ask questions with evidence.**

PodFlow is a research workspace for collecting web pages and documents, creating versioned knowledge artifacts, and chatting with the evidence behind them. Each artifact connects its findings to saved source versions, so readers can inspect the passages behind an answer.

[Open PodFlow](https://podflow-tau.vercel.app) · [Explore the evaluation](https://tanish-sarkar.github.io/podflow-evaluation/) · [Evaluation PDF](https://drive.google.com/file/d/11_mYSmXFD0z91M8MxRMDehlSIq0kRkex/view?usp=sharing) · [Evaluation repository](https://github.com/Tanish-Sarkar/podflow-evaluation)

> **Project status:** Working prototype under active development. The hosted frontend and backend have been deployed. Individual integrations and the full signed-in journey still need end-to-end verification.

## What PodFlow does

1. **Collect sources** by saving public links or uploading documents.
2. **Extract text** and preserve available source locations, such as PDF page numbers or Markdown lines.
3. **Create a knowledge artifact** with a summary, findings, source references, and an immutable version history.
4. **Ask grounded questions** across selected artifact versions and inspect the supporting citations.
5. **Reuse the result** through the artifact library, Markdown and Word exports, PDF conversion when Gotenberg is configured, and expiring share links.

### Product screenshots

The live app provides the current interface. Screenshots of the source library, artifact viewer, and cited chat can be added here after they are captured from a representative test account.

## How it works

```text
Web pages / documents
        ↓
Bounded extraction + saved source versions
        ↓
Evidence passages → structured generation → citation validation
        ↓
Versioned knowledge artifact → viewer, exports, and sharing
        ↓
Artifact-scoped chat → retrieve evidence → assess support → cited answer
```

![Diagram of the knowledge artifact pipeline](docs/DEV_DOCS_Learning/knowledge_artifact_pipeline.png)

The artifact's structured JSON is the canonical saved content. Rendered Markdown, Word, PDF, and web views use that saved version and its citations. See the [artifact pipeline guide](docs/DEV_DOCS_Learning/knowledge_artifact_pipeline.md) for the full flow.

### Retrieval and grounded chat

- Conversations attach specific artifact versions. Each accepted question records its scope, so changing attachments affects future questions.
- For specific questions, retrieval combines lexical matching with embedding similarity using reciprocal rank fusion. An overview path samples passages across the selected scope.
- A bounded LangGraph workflow assesses evidence, retries with query variants when useful, then can search saved source text and fetch eligible linked pages. Live evidence is labelled.
- The default support threshold is `0.7`. The score is an assessment rubric, not a calibrated probability. The system can return insufficient evidence when it cannot support an answer.
- Citation validation binds model-provided evidence IDs to allowed source passages. A valid citation identifies a real passage; evaluating whether it supports the claim remains a separate quality check.

## Evaluation

The RL environments evaluation used **40 questions across five public resources**. It exercised the FastAPI conversation, retrieval, evidence assessment, answer, citation, and persistence path with an isolated PostgreSQL database and fixture authentication.

| Measure | Local Phi-4 Mini | Groq Qwen 3.8 27B |
| --- | ---: | ---: |
| Expected response behavior | 7 / 40 (17.5%) | 24 / 40 (60%) |
| Completed turns | 40 / 40 | 35 / 40 |
| Completed-turn latency, P50 | 27.5 s | 21.3 s |
| Synthesis questions correctly answered | 0 / 5 | 0 / 5 |

Five Groq turns failed due to provider limits and are included in the behavior denominator. The runs used different embedding paths and evidence judges, and both had a two-clip limit. They do not isolate the effect of the answer model. The signed-in browser experience was outside this evaluation. The [evaluation report](reports/rl-evaluation/report.md) describes the methodology, metrics, sample sizes, and limitations. The [golden dataset](docs/evals/rl-environments-golden-v1.json) and [full results](docs/evals/rl-eval-final.json) are available for review.

## Technology

| Area | Tools |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, Bun |
| Backend | Python 3.13, FastAPI, SQLAlchemy, psycopg, Alembic, `uv` |
| Data and authentication | PostgreSQL, Supabase Auth and private Storage, row-level security |
| Extraction and export | Trafilatura, pypdf, python-docx, Gotenberg for PDF conversion |
| Retrieval and models | LangGraph, lexical and embedding retrieval, Groq, Gemini embeddings, optional Ollama and LM Studio |
| Testing | pytest, Ruff, Playwright, axe-core, ESLint |

The default cloud configuration uses Groq for generation and Gemini for embeddings. An optional local configuration uses Ollama with `qwen3:1.7b` and `nomic-embed-text`. See [model configuration](APPLICATION_IMPLEMENTATION.md#provider-configuration-and-quota-behavior) for details and limits.

## Run locally

### Prerequisites

- Python 3.13 and [`uv`](https://docs.astral.sh/uv/)
- Bun 1.4.2 and a Node.js version supported by the pinned Next.js release
- A configured Supabase project with Auth, PostgreSQL, a private `resource-files` Storage bucket, the restricted runtime role, and reviewed migrations
- Groq and Gemini credentials for the default cloud AI path, or a running Ollama server with the configured local models
- Gotenberg for PDF export. SearXNG is optional for title lookup.

From the repository root, create the local environment files and fill in the values appropriate for your development project:

```powershell
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env.local
```

Keep database credentials and model-provider keys in server-side configuration. The frontend file needs the Supabase project URL and publishable key plus `NEXT_PUBLIC_API_URL`. Review [backend setup](docs/18_Backend_Environment_and_Supabase_Setup.md) and [database migrations](docs/19_Database_Schema_and_Migrations.md) before applying migrations. Verify the target database and use a separate admin migration connection.

Start the backend in one terminal:

```powershell
cd backend
uv sync --all-extras --locked
uv run uvicorn podflow.api.app:create_app --factory --reload --loop podflow.api.server:loop_factory
```

Start the frontend in another:

```powershell
cd frontend
bun install --frozen-lockfile
bun run dev
```

Open `http://localhost:3000`. The API defaults to `http://localhost:8000`; its documentation is at `/api/docs`. The loop factory selects a psycopg-compatible event loop on Windows.

For local models, set `AI_BACKEND=ollama` in the backend environment and start Ollama with the configured generation and embedding models installed. Supabase is still required for the application's data and authentication. PDF export needs a reachable private Gotenberg service, described in [its deployment guide](deploy/gotenberg/README.md).

## Checks

Run backend checks from `backend/`:

```powershell
uv run ruff check .
uv run pytest
uv run alembic -c alembic.ini heads
```

Run frontend checks from `frontend/`:

```powershell
bun run lint
bun run typecheck
bun run test:resources
bun run build
bunx playwright install chromium
bun run test:e2e
```

Some PostgreSQL integration tests require a separately configured disposable local database. Browser tests may use mocked authentication or API responses. See the [testing guidance](.agents/skills/testing/SKILL.md) for setup and scope.

## Current limitations

- Text-layer PDFs are supported. Scanned PDFs need OCR, and interactive or access-restricted pages may not provide usable text.
- Multi-source synthesis and false abstention remain significant evaluation findings.
- The hosted PDF export requires a separately deployed Gotenberg service. Local Docker services are not automatically reachable from a hosted backend.
- Direct source attachments in chat, global vector search, MCP, third-party connectors, and V2 newsletter delivery remain future work.

## Repository guide

| Path | Contents |
| --- | --- |
| [`frontend/`](frontend/) | Next.js application and dashboard |
| [`backend/`](backend/) | FastAPI, extraction, knowledge generation, retrieval, and persistence |
| [`docs/`](docs/README.md) | Product, architecture, setup, and evaluation documentation |
| [`reports/rl-evaluation/`](reports/rl-evaluation/) | Standalone evaluation website and report |
| [`deploy/gotenberg/`](deploy/gotenberg/) | Private PDF converter configuration |

For the detailed application behavior and provider configuration, read [Application Implementation](APPLICATION_IMPLEMENTATION.md). The [master specification](docs/00_PodFlow_V2_Master_Specification.md) describes the broader product direction.

## Contributing

Review the [repository instructions](AGENTS.md), preserve existing work, and run the checks appropriate to your change. Open an issue or pull request with the problem, approach, and verification details.
