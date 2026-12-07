# PodFlow Engineering Skills

This directory contains focused, reusable procedures for AI agents and engineers. Start with [the onboarding guide](../../docs/17_AI_Agent_Onboarding.md), then invoke only the skills that fit the change. The skills describe procedures; they do not imply that a feature or test tool already exists.

## Skills

| Skill | Use when | Location |
| --- | --- | --- |
| Testing | Select and run relevant unit, API, integration, browser, accessibility, security, and CI checks. | [testing](testing/SKILL.md) |
| Code writing and self-review | Implement or refactor code using cohesive design and SOLID guidance. | [code-writing-standards](engineering/code-writing-standards/SKILL.md) |
| Repository audit | Producing a repeatable, read-only, evidence-backed repository report. | [repository-audit](engineering/repository-audit/SKILL.md) |

## How they work together

1. Read `docs/17_AI_Agent_Onboarding.md` and the authoritative product/implementation documents.
2. For broad or unclear state, run the read-only repository audit skill.
3. Convert the agreed requirement into observable acceptance criteria and risk-based test cases.
4. Follow `AGENTS.md` and use the code-writing skill for implementation and self-review.
5. Choose relevant sections of the testing skill; do not run every test category for every small change.
6. Run the applicable local checks and CI gates. Report blocked checks as blocked, never as passed.
7. Update implementation status and user/developer instructions when behavior or setup changes.
8. Review the diff, links, and Git state; report changed files, exact checks, remaining risks, and next steps.

## Repository command baseline

From `backend/`: `uv run ruff check .`, `uv run pytest`, and `uv run alembic -c alembic.ini heads` (after `uv sync --all-extras --locked`).

From `frontend/`: `bun run lint`, `bun run typecheck`, `bun run build`, and `bun run test:e2e` (build first; install the Playwright browser once). On Windows, the checked-in Playwright configuration supports installed Edge through `$env:PW_CHANNEL="msedge"; bun run test:e2e`.

No model benchmark harness, database container, load-test runner, visual-baseline service, deployment smoke environment, or production deployment is currently configured.



