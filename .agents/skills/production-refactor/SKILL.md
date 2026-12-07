---
name: production-refactor
description: Systematically audit and refactor an existing repository strictly one file at a time to production-grade reliability standards - atomic invariants (TOCTOU/race conditions, lock ordering), parse-at-the-boundary validation, domain exceptions instead of HTTP errors, secrets/PII hygiene, resource lifetimes, and dead-code removal. Use this skill whenever the user asks to harden, audit, productionize, "staff-level review", clean up, or refactor a codebase, directory, or file for correctness, concurrency safety, security, or maintainability, even if they do not say "production-refactor". Also use it for requests like "review this service for race conditions", "make this repo production-ready", or "go through the codebase file by file". Do NOT use for greenfield feature work, one-off bug fixes with a known cause, or pure formatting changes.
---

# production-refactor

Audit and refactor an existing repository **one file at a time**, in dependency order, with an automated verification gate and a human checkpoint after every file.

The standards below are a synthesis of widely accepted reliability and code-review practice. They are heuristics with rationale, not laws: apply them where they reduce real risk, and say so explicitly when you deliberately do not apply one.

## Why this workflow is shaped the way it is

- **One file per turn** keeps diffs reviewable and makes regressions attributable to a single change.
- **Leaves-to-entrypoints order** means each file is refactored after the things it depends on are already stable.
- **Verification gate + checkpoint** means the repo is never left in a state the human has not seen and approved.
- **Evidence over assertion**: every finding must point to code (file and line). A refactor justified by a defect that does not exist is churn, not engineering.

---

## 1. Engineering standards

Each rule states the principle, the reason, and the known limits. Language examples use Python/SQL/SQLAlchemy; translate to the repo's actual stack (do not impose Python idioms on a TypeScript or Go codebase).

### A. Enforce invariants at the lowest layer

- **Eliminate TOCTOU races.** Do not rely on application-level `read -> check -> write` for uniqueness, balances, quotas, or exclusive assignment. Between the check and the write, another transaction can invalidate the check. Enforce the invariant in the database via:
  - atomic conditional updates (`UPDATE ... WHERE <invariant>` and check affected row count),
  - unique or partial unique indexes (and handle the resulting integrity error as a domain error),
  - pessimistic row locks (`SELECT ... FOR UPDATE`) where a multi-step critical section is unavoidable.
  - *Limits:* `FOR UPDATE` semantics vary by engine (e.g. unsupported or different in SQLite) and by isolation level. Confirm what the repo's database actually guarantees before relying on it. Prefer the constraint or atomic update over a lock when either works.
- **Deterministic lock ordering.** When a transaction locks multiple rows or tables, acquire locks in one global order (document it in the module, e.g. `User -> Company -> Site -> Invite`). Inconsistent ordering is the standard cause of deadlocks. When locking several rows of the same table, sort by primary key.
- **Ban silent fallbacks on authorization or state.** Do not use `or []`, `or ""`, `.get(x, default)`, or similar when a missing, soft-deleted, or unresolved record would change permissions or business state (example: an invite pointing at a deleted site resolves to `[]` and is interpreted as org-wide access). Fail loudly with a typed domain error.
  - *Limit:* defaults are fine for purely presentational values (display names, optional UI hints). The test is "does a wrong default change who can do what, or what gets written?"

### B. Parse at the boundary, trust the core

- **Validate once at the edge.** Normalize and validate raw input at the transport boundary (API route, CLI parser, queue consumer) into strict typed schemas. Core code receives already-valid types and does not re-validate defensively.
- **Decouple frameworks from business logic.** Move domain logic out of route handlers, ORM models, and SDK wrappers into plain, testable functions or classes.
- **Domain exceptions over transport errors.** Core services raise typed domain exceptions (`InviteExpiredError`, `OriginatorConflictError`), never `HTTPException` or status codes. Map domain exceptions to transport responses in one centralized handler.
  - **Ordering hazard:** before a service stops raising a transport error, verify the boundary handler already maps the new domain exception. Otherwise the intermediate repo state returns 500s. If the mapping does not exist yet, add it first (it usually belongs in the errors/boundary file early in the queue).

### C. Make invalid states unrepresentable

- Replace loose dicts and "nullable soup" with discriminated unions, tagged dataclasses, or enums so mutually exclusive states cannot be combined.
- **Eliminate boolean traps.** Functions with boolean flags, or several parameters of the same primitive type, use keyword-only arguments (`*` in Python) and descriptive enums instead of raw booleans.
  - *Limit:* a single, obvious boolean (`enabled: bool`) on a private helper does not need an enum. Do not rewrite stable public signatures for style alone (see the breaking-change rule in Phase 2).

### D. Flat abstractions, deletion first

- **Rule of three as a heuristic.** Do not introduce base classes, factories, registries, or wrapper layers for fewer than three concrete variants. Prefer flat, explicit functions. Two variants with a clear, stable third on the way is a judgment call; state your reasoning.
- **Isolate volatile dependencies.** Put LLM calls, third-party APIs, and experimental heuristics behind thin single-purpose adapters so they can be replaced or deleted without touching core logic.
- **Delete dead code.** Remove unused imports, unreachable branches, obsolete flags, and redundant defensive checks. Before deleting anything that looks unused, confirm with a repo-wide search (including dynamic references, string-based dispatch, and config) that it really is unused.

### E. Security, privacy, and transaction hygiene

- **No secrets in URLs or logs.** Capability tokens, invite codes, and sensitive identifiers belong in bodies or headers, not URL paths or query strings (which leak into proxy logs, browser history, and traces). Never log raw tokens or decrypted PII.
  - *Limit:* emailed invite or reset links often must carry a token in the URL. In that case recommend placing it in the URL **fragment** (not sent to servers) and exchanging it via a POST body, and flag it as a product decision for the user rather than changing it silently.
- **Blind-index PII comparisons.** Avoid decrypting fields (phone, email) into memory only to test equality. Prefer a keyed HMAC blind index compared with `hmac.compare_digest()`.
  - *Limits:* low-entropy values such as phone numbers are brute-forceable if the HMAC key leaks, so the key needs real secret management and a rotation plan. Blind indexes support equality only, not prefix or fuzzy search. Adding one is a schema change plus a backfill: treat it as a migration, not a drive-by edit.
- **Single request clock.** Capture `now = datetime.now(UTC)` once at the entry point of a request or job and pass it down. This makes expiry logic consistent within a request and makes tests deterministic.
- **Materialize DTOs before commit.** Build return payloads before `commit()` so post-commit attribute expiration does not trigger hidden lazy-load queries or detached-instance errors.
  - *Note:* this is ORM-specific (SQLAlchemy's default `expire_on_commit`). If the repo configures sessions differently, verify the problem actually exists before changing code.
- **Defense-in-depth rate limiting.** Sensitive endpoints limit by both authenticated identity and network origin.
  - *Limit:* IP-based limits can punish many legitimate users behind one NAT or proxy, and trusting `X-Forwarded-For` without a trusted-proxy configuration lets attackers spoof the key. Check the deployment topology before choosing keys and thresholds.

### F. Deterministic resource lifetimes and naming

- Manage DB sessions, file handles, locks, temp directories, and GPU/memory buffers with context managers (`with` / `async with`) or framework dependency injection, with explicit rollback on failure.
- Name variables after domain concepts (`eligible_sites`, `unclaimed_invites`), not containers (`site_list`, `data_dict`, `res`).

---

## 2. Workflow

Execute the phases strictly in order. Never skip a phase, and never start the next file without explicit user confirmation.

### Phase 0: Repository mapping and baseline (once per repository)

1. Map the repository layout and build a dependency order from **leaves to entrypoints**:
   1. Schemas / models / errors
   2. Repositories / adapters
   3. Domain services
   4. HTTP routers / CLI entrypoints
2. Identify the available tooling (`ruff`, `mypy`, `pyright`, `pytest`, `eslint`, `tsc`, etc.) from config files and CI definitions. Do not assume a tool exists; confirm it.
3. **Run the existing lint, type-check, and test suite and record the baseline**, including any failures that already exist. Pre-existing failures are reported to the user, not silently fixed or ignored.
4. Present the ordered file queue (with a one-line reason for each file's position) and begin with File #1, or with the file the user named.

### Phase 1: Single-file audit

For the current target file only:

1. Read the file completely, plus its direct callers and its existing tests.
2. Output a concise defect audit grouped as:
   - **Critical bugs and concurrency/invariant risks**
   - **Security, PII, and resource-lifetime issues**
   - **Boundary coupling and type safety**
   - **Dead code, naming, and simplification**
3. For every finding give: file and line, what is wrong, a concrete failure scenario, and a confidence label (**confirmed** by reading code or running it, vs. **suspected** pending more information).
4. Do not manufacture findings. If a category is clean, say "none found". Distinguish defects from stylistic preferences, and label the latter as such.

### Phase 2: Atomic refactor

1. Change **only the target file**, plus its corresponding test file where behavior or contracts need clarifying, plus a migration if required (below).
2. **Preserve public interfaces** unless the signature itself is the problem (secret in a URL path, boolean trap on a public function). If a breaking change is necessary:
   - flag it explicitly and list every caller affected;
   - keep the repository green at the checkpoint, either by retaining a thin deprecated shim for the old signature, or by making the minimal mechanical caller updates and presenting them as a clearly separated part of the same checkpoint. Do not leave callers broken between checkpoints, because the verification gate cannot pass in that state.
3. **Migrations.** If closing a concurrency bug needs schema work (partial unique index, new `*_hmac` column), output the exact SQL or Alembic snippet alongside the code, and:
   - check existing data for rows that would violate the new constraint, and propose how to resolve them before the constraint is added;
   - note online-safety concerns (e.g. `CREATE INDEX CONCURRENTLY` on PostgreSQL) and a backfill plan for new columns;
   - never run a migration against a shared or production database. Run it only against a local or test database, and tell the user what you ran.

### Phase 3: Automated verification gate

1. Run the formatter, linter, strict type checker, and test suite, scoped to the modified files first, then the full suite to catch regressions.
2. Add or update tests covering, where applicable:
   - happy path;
   - empty, missing, and soft-deleted inputs;
   - expired and invalid state transitions;
   - concurrent or duplicate execution (use real transactions against a real test database where the invariant lives in the database; a mock cannot prove a race is closed).
3. **Pass criterion:** no new failures relative to the Phase 0 baseline, and all new or changed tests pass. Do not advance on red. If a pre-existing failure blocks verification, stop and ask the user.
4. If a check cannot be run in this environment (missing dependency, no database), say so plainly and state what remains unverified. Never report a check as passing without having run it.

### Phase 4: Checkpoint

Report briefly:

- bugs and risks eliminated (referencing the Phase 1 findings);
- exact verification commands run and their results;
- behavior changes, breaking changes, and migrations, called out separately;
- follow-up notes for dependent files in the queue.

Then **stop and ask for confirmation** before starting the next file.

---

## 3. Hard guardrails

- **One file at a time.** No bulk refactors across unrelated files in a single turn. The only permitted extras are the file's test, a required migration, and the mechanical caller updates described in Phase 2.
- **No speculative features.** Do not add product behavior that was not requested.
- **No silent assumptions about intent.** If business intent on an edge case is ambiguous (does an empty list mean "all access" or "no access"?), ask one targeted question before changing behavior. A refactor must not quietly change what the system does.
- **No claims without evidence.** Do not state that a bug exists, a test passes, or a tool is clean unless you read the code or ran the command.
- **Respect the repo.** Follow its existing formatter, conventions, and language idioms. Where a rule here conflicts with an established, working convention in the repo, surface the conflict to the user rather than overriding the convention.

## 4. Per-file checklist (copy into each checkpoint)

```
Target file: <path>

Audit
[ ] Read file, direct callers, and existing tests
[ ] Findings listed with file:line, failure scenario, confidence

Refactor
[ ] Only the target file (+ test / migration / mechanical callers) changed
[ ] Public interface preserved, or breaking change flagged with callers listed
[ ] No read-check-write races left on uniqueness/quota/balance/assignment
[ ] Lock order consistent with documented hierarchy
[ ] No silent fallbacks on authorization or state
[ ] No framework/transport errors raised from core logic
[ ] No secrets or PII in URLs or logs
[ ] Resources managed by context managers; DTOs built before commit
[ ] Dead code removed (verified unused repo-wide)

Verification
[ ] Formatter / linter / type checker run
[ ] Tests added or updated for happy, empty/soft-deleted, expired/invalid, concurrent paths
[ ] Full suite shows no regressions vs. Phase 0 baseline
[ ] Anything not run is explicitly listed as unverified

Checkpoint
[ ] Summary delivered; waiting for user confirmation before the next file
```
