---
name: testing
description: Plan and run appropriate PodFlow tests for code changes, including unit, API, integration, browser, accessibility, security, and CI checks.
---

# Testing

Choose only the sections relevant to the change and its risk. Inspect current code, tests, package scripts, and CI before choosing commands; do not assume a planned feature or tool exists. Report commands, results, skipped checks, and whether dependencies were real or mocked.

## Unit

For deterministic logic, test observable outcomes and meaningful boundary and failure cases with small fixtures. Mock external I/O at its boundary. Backend: run the relevant file under `backend/tests/` with `uv run pytest <path> -q` from `backend/`. Check `frontend/package.json` for current frontend test scripts.

## API and security

For changed endpoints, check request and response contracts, validation, failure behavior, authentication, and authorization as applicable. Cover cross-owner access at the data boundary. JWT verification needs real signed test tokens; mocking the verifier only checks wiring. For URL ingestion, uploads, or sharing, consider the applicable SSRF, size, expiry, revocation, and data-scope boundaries. Do not expose secrets in test output or target production services. Backend API tests are under `backend/tests/api/`.

## Integration and migrations

Exercise real persistence, serialization, transactions, or provider boundaries where relevant. Use disposable, explicitly isolated data and clean it up; never run destructive tests against a shared or production database. Check the prerequisites in `backend/tests/integration/` before running `uv run pytest tests/integration -q`. `uv run alembic -c alembic.ini heads` checks the migration graph, not a database upgrade. Report which services were real and any missing prerequisites.

## Browser, end-to-end, and accessibility

Use Playwright for relevant user journeys and browser behavior. From `frontend/`, use `bun run build` followed by `bun run test:e2e` when appropriate; on Windows, `$env:PW_CHANNEL="msedge"` selects the installed Edge fallback. Inspect the current Playwright configuration and test files for supported browsers and viewports. Use isolated accounts and data for real end-to-end workflows; mock-only UI checks do not prove backend integration.

For accessibility changes, check names, roles, keyboard and focus behavior, responsive states, and relevant axe checks. Automated checks do not replace manual checks for contrast, reflow, motion, and assistive technology where applicable. Report the states, browser, and viewports actually checked.

## CI and quality gates

Inspect the current workflows and relevant scripts before reporting their coverage. Run focused checks first and the broader checks appropriate to the change. Distinguish local results from observed hosted CI results; report missing infrastructure or credentials as blocked rather than passed.
