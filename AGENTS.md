# PodFlow repository instructions

These instructions apply throughout the repository. Also follow more specific `AGENTS.md` files in the directory being changed, including the frontend and backend instructions.

## Working in this repository

- Understand the request, relevant code, tests, configuration, and current Git state before changing behavior. Preserve unrelated work.
- Make the smallest complete change that meets the requirement. Follow existing architecture and reuse suitable infrastructure; avoid speculative abstractions, dependencies, and unrelated refactoring.
- Keep modules cohesive, data ownership clear, public interfaces stable, and names and control flow readable. Document non-obvious decisions and update relevant setup, API, schema, or product documentation when behavior changes.
- Validate untrusted input at boundaries, enforce authorization in backend data operations, handle failures explicitly, and manage resources and transactions reliably. Do not commit or log real credentials, tokens, private data, or other secrets. Configure environment-specific values outside code.
- Choose verification based on the change and its risks. Use the relevant sections of [.agents/skills/testing/SKILL.md](.agents/skills/testing/SKILL.md); report what ran, any failures or blocked checks, and what remains unverified. Review the final diff and Git state.

## Refactoring and reliability

Apply these checks when relevant to the requested change; establish a baseline and work in reviewable increments for broader refactors.

- Identify actual defects with evidence and a concrete failure scenario. Inspect callers and tests before changing an interface; preserve compatibility or update affected callers as part of a coherent change. Distinguish suspected issues from confirmed defects.
- Enforce concurrent invariants at the data layer using appropriate constraints, atomic operations, or locks. Confirm database semantics and use consistent lock ordering. Do not use defaults that silently change authorization or business state.
- Validate and normalize inputs at the boundary. Keep domain logic and errors independent of transport where appropriate, and ensure errors are mapped at the boundary before changing existing behavior.
- Remove dead code only after checking static and dynamic references. Use thin adapters for volatile dependencies when they solve an existing coupling problem.
- For schema changes, consider existing data, constraint violations, backfills, and online migration safety. Use an isolated test database for destructive verification; do not run migrations against shared or production databases without authorization.
- Inspect framework and ORM behavior before changing transaction or resource lifetimes. Protect secrets and sensitive data in logs and URLs; assess token transport and rate limits against the actual deployment and requirements.
- Verify the affected behavior, including failure or concurrency cases where relevant, and report remaining risks and any breaking behavior.

## Task-specific skills

Use [code-writing-standards](.agents/skills/engineering/code-writing-standards/SKILL.md) for implementation and self-review. See [.agents/skills/README.md](.agents/skills/README.md) for testing and the separate repository-audit procedure. For commits, branches, versioning, or pushes, consult [.agents/skills/git-workflow-and-versioning/SKILL.md](.agents/skills/git-workflow-and-versioning/SKILL.md). Apply other skills when their task is relevant.

