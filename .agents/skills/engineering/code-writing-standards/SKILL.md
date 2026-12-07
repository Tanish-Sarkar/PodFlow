---
name: code-writing-standards
description: Apply PodFlow engineering standards when implementing or refactoring code, including SOLID design and focused self-review.
---

# Code writing and self-review

Use this skill for implementation and refactoring. Follow the root and applicable nested `AGENTS.md` files. Inspect the requested behavior, nearby code, callers, tests, and existing conventions before editing; preserve unrelated work. Choose the smallest complete change that fits the existing system.

## Design and SOLID

Apply SOLID as design guidance, proportionate to the problem:

- **Single responsibility:** give each module or file a clear, cohesive purpose and reason to change. Keep closely related code together; split a file when responsibilities or change patterns are actually distinct, not merely to satisfy a file-size rule.
- **Open/closed:** make likely changes possible without repeatedly modifying unrelated behavior, but avoid extension points for hypothetical requirements.
- **Liskov substitution:** implementations of a shared contract must honor its documented behavior, invariants, and error expectations.
- **Interface segregation:** keep interfaces focused on what their consumers need; do not force unrelated dependencies on callers.
- **Dependency inversion:** keep domain decisions independent of volatile infrastructure when an existing boundary or a small adapter provides practical value. Do not add layers merely to follow the principle.

Prefer clear names, explicit control flow, stable contracts, and existing dependencies. Validate external input at boundaries, enforce authorization and data invariants at the appropriate layer, manage resources and transactions reliably, and keep secrets and sensitive data out of logs. Address concurrency with constraints, atomic operations, or locks where the actual data store requires them. Measure before optimizing. Preserve behavior unless the task calls for a change; explain necessary breaking changes and migrations.

## Self-review before delivery

1. Review the diff and affected callers: does every change support the request, respect ownership boundaries, and keep each file cohesive? Remove accidental debug code and unnecessary complexity.
2. Trace relevant success and failure paths, including invalid inputs, authorization, concurrency, and cleanup where applicable. Check that exceptions and user-facing errors are handled at the correct boundary.
3. Choose meaningful verification for the risk using [the testing skill](../../testing/SKILL.md). Run applicable checks; report exact failures, blocked checks, and remaining uncertainty without claiming unrun checks passed.
4. Update documentation when behavior or operation changes. Summarize the change, verification, and material risks. A self-review supports human review; it does not imply approval or a repository-wide audit.

For an explicitly requested repository-wide assessment, use [the repository audit skill](../repository-audit/SKILL.md), which is read-only by default.
