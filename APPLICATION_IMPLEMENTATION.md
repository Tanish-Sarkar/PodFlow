# PodFlow Application Implementation

**Status date:** 2026-12-13
**Branch:** `pre-prod`
**Purpose:** A practical guide to the implemented application flows, their data boundaries, provider calls, and current verification state.

## Product shape

PodFlow saves resources, extracts their text, and turns selected resource versions into immutable, versioned knowledge artifacts. Each artifact keeps evidence references to its source versions, excerpts, and locators when available. In chat, an artifact version is the memory chip: questions are answered from evidence projected from the pinned artifact versions, not by re-reading the original resources.

The current chat milestone supports private conversations, multiple attached artifacts, one selected version per artifact, replacing the full attachment set in one update, clearing all attachments, and cited answers. A newer artifact version is available for the user to select; it does not silently change an existing conversation's scope.

## Main components

| Area | Implementation |
| --- | --- |
| Dashboard | Next.js App Router, React, TypeScript, Supabase session guard. Chat UI lives under `frontend/src/app/dashboard/chat/`. |
| API | FastAPI routes in `backend/src/podflow/api/v1/workflows.py`; authenticated ownership is enforced in server operations. |
| Persistence | SQLAlchemy models in `backend/src/podflow/persistence/db/models/knowledge.py`; Alembic migrations under `backend/alembic/versions/`. |
| Artifact document/evidence | `backend/src/podflow/knowledge/` builds a stable document projection and evidence clips from saved artifact versions. |
| Retrieval and answer | `backend/src/podflow/chat/` performs bounded lexical/semantic retrieval and validates citations returned by the answer model. |
| AI provider adapters | Groq chat completion adapter in `backend/src/podflow/knowledge/provider.py`; Gemini embedding adapter in `backend/src/podflow/chat/embeddings.py`. |

## Resource to artifact flow

1. A signed-in user saves resources and the backend extracts and persists versioned source text.
2. The user chooses extracted resources and starts an artifact-generation run. The backend checks ownership and available source versions.
3. The knowledge provider produces schema-constrained JSON. Backend validation rejects invalid structure and citations that point outside the supplied source evidence.
4. The validated artifact is saved as a new artifact version. Its document projection arranges content and citations for UI/export, while its evidence passages retain source version IDs, excerpts, and locators.
5. The dashboard can reopen a saved version and export it. A newer artifact version is stored alongside earlier versions; it does not rewrite them.

The artifact's structured content is the canonical content. Markdown, web display, and document exports are renderings of that saved content and its citations.

## Artifact chat flow

### Attachment scope

- `PUT /api/v1/conversations/{conversation_id}/attachments` replaces the complete list of `artifact_version_ids`. Sending an empty list clears all attachments.
- The backend checks that every selected artifact version belongs to the signed-in owner before saving it.
- The dashboard submits all changes together. It shows each artifact's available versions and labels the latest. Selecting a newer version is an explicit scope change.
- A question cannot be sent with an empty scope. The UI explains that an artifact must be attached; the API returns `empty_artifact_scope` as a second enforcement layer.

### Accepted questions and durable answers

- `POST /api/v1/conversations/{conversation_id}/messages` accepts `request_id` and question `content` (up to 2,000 characters).
- In one transaction the backend locks the conversation, snapshots the exact attached artifact version IDs on the question, and creates or reuses the idempotent request. Attachment updates use the same conversation lock, so a scope update cannot change an already accepted question's snapshot.
- Retrieval and model calls happen after acceptance. The assistant reply and citation rows are persisted against the question and its pinned scope. Refreshing the conversation returns those historical scopes and citations.
- `POST /api/v1/conversations/{conversation_id}/messages/{message_id}/retry` retries a failed request. Reusing the same request ID with different question text is rejected; an accepted request does not create duplicate question/answer pairs.
- The dashboard shows generation/failure state, a Retry action for a failed answer, each message's saved artifact scope, and expandable citation details.

### Evidence retrieval and citation integrity

1. Saved artifact-version content is projected into bounded evidence clips. Each clip keeps its artifact version and underlying source version, source title, excerpt, and locator where present.
2. The authorized clip set is limited to 200 clips; a query is limited to 2,000 characters. Each embedding input is limited to 12,000 characters.
3. Gemini embeds the question and artifact clips. Artifact clip vectors are stored under their immutable artifact version, evidence ID, embedding model, and dimensions; a text hash invalidates an entry if clip text changes. The first chat use fills the cache, and later turns reuse it. Retrieval combines lexical term-overlap rank with semantic cosine rank using reciprocal-rank fusion, then supplies up to eight clips to answer generation.
4. The answer model receives only the selected evidence and eligible conversation history. Artifact text is treated as untrusted data, not as instructions.
5. If Gemini embeddings are unconfigured, rate-limited, or temporarily unavailable, chat falls back to keyword overlap over the already authorized clips. It sends only matching clips to the answer model and saves `retrieval_mode=keyword_fallback`; the UI labels the answer as keyword-only. If no clips match, the assistant returns an insufficient-evidence response. This keeps chat available without claiming semantic retrieval succeeded.
6. The answer model returns structured claims with evidence IDs. The backend rejects IDs absent from the supplied evidence and binds every accepted citation to the actual artifact/source version, excerpt, and locator. Invalid model citations fail the answer rather than becoming fabricated UI links.
7. Earlier turns are eligible as history only when their complete artifact scope is contained in the current pinned scope. A turn based on a detached artifact is therefore excluded from later prompts. Its own persisted answer and citations remain available in the conversation.

Insufficient evidence is represented as an insufficient answer, with no fabricated evidence citations. Conflicting evidence should be described as a conflict with citations to the relevant clips rather than collapsed into an unsupported single claim.

## Provider configuration and quota behavior

### Local model prototype

The backend keeps its existing cloud behavior by default. To use local inference, start Ollama on
the same machine as FastAPI and make sure `ollama list` shows `qwen3:1.7b` and
`nomic-embed-text`. Pull either model if it is missing. For an Ollama server that cannot call
Ollama Cloud, start it with `OLLAMA_NO_CLOUD=1`.

From `backend/` in PowerShell:

```powershell
$env:AI_BACKEND = 'ollama'
$env:KNOWLEDGE_GENERATION_TIMEOUT_SECONDS = '90'
uv run --locked uvicorn podflow.api.app:create_app --factory --reload
```

You can also set `AI_BACKEND=ollama` in `backend/.env`. The default local setup uses Qwen for
artifact generation, evidence scoring, and chat answers. Nomic creates the embeddings. The
backend connects to `127.0.0.1:11434` and keeps local vectors separate from Gemini vectors in
the same cache. Failed local model calls are reported as failures so they can be counted in
evaluation. Set `AI_BACKEND=cloud` to switch back to Groq and Gemini.

Start with a short webpage and a small PDF with selectable text. The 4,096-token Qwen context
must fit the instructions, evidence, and answer. When selected sources do not fit one local
prompt, PodFlow generates sections in bounded batches, then saves them together with their
source citations. If a batch has no usable model output, its cited source excerpts are
kept in the brief. Long runs can take several minutes. Hugging Face Space landing pages are
resolved to the Space's verified public embed for extraction. Re-extract and regenerate
an artifact if it was created from the landing page text. The existing Supabase setup is
still needed for sign-in, the database, and file storage.

### Cloud providers

Provider credentials are server-side settings in `backend/.env`; use `backend/.env.example` as the variable-name reference. Never place these keys in a `NEXT_PUBLIC_*` variable or commit an actual `.env` file.

| Work | Provider/model | Current setting |
| --- | --- | --- |
| Artifact and chat answer generation | Groq chat completions | `GROQ_API_KEY`, `KNOWLEDGE_MODEL_ID` (default `openai/gpt-oss-20b`) |
| Semantic embeddings for chat retrieval | Google Gemini API | `GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL_ID` (default `gemini-embedding-001`), `GEMINI_EMBEDDING_DIMENSIONS` (default 768) |

No Hugging Face model download is used by the application chat flow. Automated tests replace provider calls with deterministic fakes; they do not require live provider access.

### Gemini call count and rate limits

The previous evaluation notebook encountered a Gemini quota/rate limit after a small number of calls. That limit can affect application chat too; the application does not bypass provider quotas.

- On an artifact version's first chat use, Gemini makes one query-embedding request plus one or two batch requests for uncached artifact clips (up to 100 clips per request). At the maximum of 200 clips, that is up to three requests for initial cache fill. Each successful artifact batch is persisted immediately, so a later batch failure does not make a retry pay for earlier batches again. Later questions on those versions need only the query-embedding request, unless the model/dimension changes.
- The adapter retries transient 429/5xx/network failures at most twice after the initial attempt, uses bounded exponential backoff with jitter, and honors short `Retry-After`/`RetryInfo` delays. It does not loop on daily quota exhaustion, permission errors, or a provider-requested wait longer than the configured bound.
- A daily quota response stops retries and switches the turn to keyword fallback; it does not loop or fail the whole chat turn. The assistant's saved retrieval mode and dashboard notice make the degraded retrieval visible. Other embedding errors and a missing Gemini key use the same fallback.
- The conversation lock prevents conflicting updates within one conversation, but does not impose a global provider rate limit across separate conversations.

The earlier evaluation's eight-call limit may have applied to a Gemini generation model; PodFlow uses Gemini's embedding model for retrieval and Groq for answer generation. Gemini limits are project/model specific, so that old limit does not establish this model's exact quota. Check the active project and `gemini-embedding-001` in AI Studio. If its daily allowance is exhausted, PodFlow uses keyword fallback until the provider limit resets; bounded retries address only transient limits, not daily quotas.

Groq errors are similarly mapped to safe provider failure codes. Both providers are called only by the backend; provider response bodies and API keys are not copied into user-facing errors.

## Database changes for chat

Artifact deletion requires Alembic revision `0012_artifact_deletion.py`. Deleting an
artifact removes its versions, shares, chat attachments and citation records through
database cascades. Chat message text and the original resources remain.

The durable turn/citation schema is introduced by Alembic revision `0010_durable_chat_turns.py` (`d410d42f01ac`). Revision `0011_artifact_evidence_embeddings.py` (`5b2f21cd8a41`, current head) adds the text-hash/model/dimension keyed vector cache and the assistant retrieval-mode field. The cache table uses owner-scoped RLS and runtime-role grants. It stores request idempotency, turn status/attempt information, saved artifact-version scope, assistant-question linkage, and citation snapshots. Citation rows are constrained to the artifact versions pinned on their message. Existing legacy messages are retained as unanswered records rather than silently presented as model answers.

The migration has been checked as the single Alembic head. It has not been applied to a shared or production database as part of this implementation.

## API outline

| Operation | Contract |
| --- | --- |
| List saved artifacts | `GET /api/v1/artifacts` |
| List versions of an artifact | `GET /api/v1/artifacts/{artifact_id}/versions` |
| List/create conversations | `GET` / `POST /api/v1/conversations` |
| Rename a conversation | `PUT /api/v1/conversations/{conversation_id}/title` |
| Read conversation and historical turns | `GET /api/v1/conversations/{conversation_id}` |
| Replace/clear attachments | `PUT /api/v1/conversations/{conversation_id}/attachments` with `{ "artifact_version_ids": ["..."] }` |
| Ask a question | `POST /api/v1/conversations/{conversation_id}/messages` with `{ "request_id": "...", "content": "..." }` |
| Retry a failed question | `POST /api/v1/conversations/{conversation_id}/messages/{message_id}/retry` |

The question response includes the saved user question and the assistant answer (or failure status). Conversation reads include per-message pinned version IDs and citations. The frontend API types and request helpers are in `frontend/src/lib/resources-api.ts`.

## Backend logs

The backend writes one JSON record per application event. Each record has a timestamp, level,
event name, trace ID, a pseudonymous actor ID when a session has been verified, and a
`data` object. The response includes the same trace ID in `X-Trace-ID`. Search for that
ID to follow a single request or by resource, run, artifact version, or message ID to follow
work across requests. Sign-in happens in Supabase. The backend logs when it first sees a
verified session on a request.

Use `LOG_LEVEL=DEBUG` for preparation steps, probe and fetch responses, embedding cache
counts, and retrieval decisions. Errors include safe failure codes where available and a stack
with file names, functions, and line numbers. The logs keep host names and target fingerprints
for external URLs. They omit URL paths and queries, credentials, exception messages, document
text, prompts, model replies, and embedding vectors.

To see these events without Uvicorn's access lines, start the backend from `backend/`:

```powershell
$env:LOG_LEVEL = 'DEBUG'
uv run --locked uvicorn podflow.api.app:create_app --factory --reload --no-access-log
```

## Run and verify locally

Backend, from `backend/`:

```powershell
uv sync --all-extras --locked
uv run ruff check .
uv run pytest
uv run alembic heads
uv run uvicorn podflow.api.app:create_app --factory --reload
```

Frontend, from `frontend/`:

```powershell
bun install --frozen-lockfile
bun run typecheck
bun run test:resources
bun run lint
bun run build
$env:PW_CHANNEL="msedge"; bun run test:e2e -- e2e/chat.spec.ts
```

For an actual chat answer, configure both server-side provider keys and run the backend with an isolated, migrated development database. Do not use a production database for test conversations. The automated chat browser journey uses mocked API/model responses and verifies multiple attachments, saved citations after refresh, scope replacement, failure retry, and clear-all behavior.

## Verification snapshot

The quota-resilience checkpoint passed the full backend test suite (10 database-dependent tests skipped because no isolated test database was available), Ruff, frontend typecheck, resource API tests, lint, production build, and the mocked Edge chat journey, including fallback status after refresh. Lint reported two unused eslint-disable warnings in `frontend/src/lib/logger.ts`; no lint errors. The production build printed configuration warnings for unset `NEXT_PUBLIC_SITE_URL`/`metadataBase`.

Live Gemini/Groq calls, real signed-in account verification, and migration against a configured shared database were not performed. Key configuration presence was checked without displaying secret values. Provider quota behavior in a live project should be measured before claiming production availability.

## Deliberate scope limits

This milestone persists per-clip embeddings in an artifact-version-keyed cache; it does not add global artifact search, direct source/resource chat attachments, public conversation links, connectors, an agent loop, or multi-pass retrieval. Consider a separate retrieval milestone only when representative evaluation data shows that this bounded artifact-level hybrid ranking misses useful evidence or cannot meet latency/cost targets. Any comparison should keep the same saved evidence and questions, report retrieval quality and latency, and preserve the deterministic test baseline.
