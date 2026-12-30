# Code Bloat: Identification, Prevention and Refactoring

A practical engineering reference for human-written and AI-generated code, with Python, FastAPI and LLM-system examples.

## 1. Definition

Code bloat is implementation complexity that exceeds what is justified by functional requirements, non-functional requirements, and credible future needs. It can appear in source code, architecture, dependencies, configuration, tests and documentation.

Bloat is not simply a high line count. Explicit error handling, readable intermediate variables, security checks and useful tests may increase line count while reducing operational risk. Optimize for maintainability, correctness and total cost of ownership, not minimum lines.

## 2. Common forms of bloat

| Type | Warning sign | Preferred remedy |
|---|---|---|
| Dead code | Unreachable branches, unused imports or functions | Verify references and remove |
| Duplication | Same business rule maintained in multiple places | Consolidate genuinely shared rules |
| Verbosity | Boilerplate obscures intent | Use idiomatic language constructs |
| Over-abstraction | Interfaces and factories with no useful variation | Prefer direct functions or classes |
| Wrapper bloat | Layers only forward arguments | Call the underlying component directly |
| Speculative features | Unrequested modes and extension points | Implement when justified |
| Dependency bloat | Large package for a trivial operation | Prefer existing dependencies or standard library |
| Configuration bloat | Every constant becomes a setting | Expose only operationally meaningful settings |
| Defensive bloat | Repeated checks for already validated data | Validate at trust boundaries |
| Error-handling bloat | Catch-log-rethrow repeated at every layer | Handle errors where recovery or translation is possible |
| Comment bloat | Comments restate obvious code | Explain intent, constraints and tradeoffs |
| Test bloat | Repeated tests of identical behavior | Cover distinct behaviors and failure modes |
| Architectural bloat | Infrastructure without workload justification | Start with the simplest adequate architecture |

## 3. Examples and solutions

### 3.1 Unnecessary verbosity

Before:
```python
def is_adult(age: int) -> bool:
    if age >= 18:
        result = True
    else:
        result = False
    return result
```
After:
```python
def is_adult(age: int) -> bool:
    return age >= 18
```
Why: the comparison already produces a Boolean. Do not compress complex expressions merely to save lines.

### 3.2 Dead code and unused compatibility paths

Before:
```python
def normalize(text: str) -> str:
    return text.strip().lower()
    return text  # unreachable
```
After:
```python
def normalize(text: str) -> str:
    return text.strip().lower()
```
Use static analysis, reference searches and tests. Public APIs, dynamic imports, framework registration and externally invoked scripts may have callers invisible to static analysis; verify before deleting.

### 3.3 Duplicate business logic

Before:
```python
def invoice_total(amount):
    return amount * 1.18

def checkout_total(amount):
    return amount * 1.18
```
After, assuming both truly use the same tax policy:
```python
from decimal import Decimal

TAX_RATE = Decimal('0.18')

def total_with_tax(amount: Decimal) -> Decimal:
    return amount * (1 + TAX_RATE)
```
The example uses an illustrative rate, not a universal tax rule. Define currency rounding separately according to requirements. Do not merge coincidentally identical rules that may evolve independently.

### 3.4 Excessive abstraction and wrappers

Before:
```python
class GreetingService:
    def greet(self, name):
        return f'Hello, {name}'

class GreetingFactory:
    def create(self):
        return GreetingService()

class GreetingManager:
    def run(self, name):
        return GreetingFactory().create().greet(name)
```
After:
```python
def greet(name: str) -> str:
    return f'Hello, {name}'
```
Factories are useful when construction is complex or implementation selection is real. Wrappers can justify themselves through instrumentation, policy enforcement or stable boundaries.

### 3.5 Dependency bloat

Before:
```python
import pandas as pd
average = pd.Series([10, 20, 30]).mean()
```
After:
```python
from statistics import mean
average = mean([10, 20, 30])
```
Check behavior for empty inputs, missing values and numeric types before replacing a dependency. The two APIs are not universally equivalent.

### 3.6 Speculative configuration

Before:
```python
class Settings:
    enable_greeting = True
    greeting_prefix = 'Hello'
    greeting_separator = ', '
    greeting_suffix = '!'
```
After, for a fixed product requirement:
```python
def greet(name: str) -> str:
    return f'Hello, {name}!'
```
Keep genuine environment-specific settings such as service URLs, timeouts and secrets configurable. Never hardcode secrets.

### 3.7 Redundant validation

Before:
```python
from pydantic import BaseModel, Field

class Query(BaseModel):
    text: str = Field(min_length=1)

def process(query: Query):
    if not isinstance(query.text, str):
        raise TypeError('Expected string')
    if len(query.text) < 1:
        raise ValueError('Empty query')
    return query.text.upper()
```
After:
```python
def process(query: Query) -> str:
    return query.text.upper()
```
Assumes the object came through normal Pydantic validation and has not been mutated or constructed without validation. Keep authorization, business invariants and validation at independent trust boundaries. Whitespace-only input requires a separate rule if prohibited.

### 3.8 Repeated error handling and logging

Before:
```python
def load_user(repo, user_id):
    try:
        return repo.get(user_id)
    except Exception:
        logger.exception('Failed to load user')
        raise
```
After, if a centralized request handler already logs unexpected failures:
```python
def load_user(repo, user_id):
    return repo.get(user_id)
```
Catch exceptions locally when you can recover, translate a domain error, release resources or add otherwise unavailable context. Preserve traceback and request correlation. Avoid logging sensitive payloads.

### 3.9 Comment and documentation bloat

Before:
```python
# Increment the retry count by one
retry_count += 1
```
After:
```python
retry_count += 1
```
A useful comment instead explains why retries are bounded or why an operation must be idempotent. Keep public contracts, non-obvious invariants and operational documentation.

### 3.10 Test bloat

Before: three separate tests repeat setup and check the same status code for equivalent valid inputs.

After:
```python
import pytest

@pytest.mark.parametrize('age, expected', [(17, False), (18, True), (19, True)])
def test_is_adult(age, expected):
    assert is_adult(age) is expected
```
Parameterization reduces boilerplate while preserving boundary coverage. Do not remove distinct integration, security, concurrency or regression tests merely because they exercise the same function.

## 4. Architectural bloat in FastAPI and LLM systems

| Need | Start with | Add complexity when justified |
|---|---|---|
| HTTP API | FastAPI modular monolith | Independently deployed services for isolation or ownership |
| LLM call | Provider SDK and a small adapter if useful | Routing framework for actual multi-provider requirements |
| Retrieval | Baseline vector or lexical search | Hybrid retrieval, reranking or decomposition after evaluation |
| Workflow | Explicit Python control flow | Durable workflow engine for resumability and complex orchestration |
| Background work | Appropriate bounded worker | Broker and distributed workers for durability or throughput |
| Storage | One suitable database | Cache or specialized store for measured access patterns |
| Deployment | Container and suitable hosting | Kubernetes when operational needs justify it |
| Observability | Structured logs, request IDs and useful metrics | Distributed tracing when cross-service diagnosis requires it |

These are starting points, not universal prescriptions. Reliability, compliance, tenancy and expected load can justify complexity before production traffic arrives. FastAPI in-process background tasks are not a durable queue.

## 5. AI-generated code bloat (deep dive)

Coding agents can generate working code that passes tests while increasing maintenance burden. The problem is not that AI-generated code is inherently inferior; it is that generation is cheap, whereas reviewing, operating and maintaining the result is not. Broad prompts, incomplete repository context and poorly specified acceptance criteria can encourage unnecessary implementation.

### 5.1 Common agent-generated failure patterns

| Pattern | What to inspect | Remedy |
|---|---|---|
| Scope creep | Unrelated files, formatting changes, renamed APIs | Revert unrelated changes; constrain task scope |
| Duplicate utilities | New helpers resembling existing modules | Search repository first and reuse appropriate code |
| Abstraction inflation | Service/factory/manager/provider chains | Require a concrete reason for every layer |
| Compatibility ghosts | Old and new paths coexist without callers | Verify migration requirements; remove obsolete paths |
| Fallback proliferation | Broad exceptions silently trigger alternative paths | Define explicit failure policy and observable fallbacks |
| Dependency inflation | New packages for simple operations | Review lockfile and dependency justification |
| Configuration explosion | Unused flags, speculative provider settings | Keep only supported operational choices |
| Test theater | Mock-heavy tests mirror implementation | Assert public behavior and meaningful failure cases |
| Documentation inflation | Repeated README sections and obvious comments | Maintain one authoritative explanation |
| Architecture drift | Agent creates parallel patterns instead of existing conventions | Inspect neighboring implementations before editing |
| Unbounded orchestration | Agent loops and retries lack budgets | Bound attempts, time, tokens and cost |
| False resilience | Errors converted into empty or successful responses | Preserve failure semantics and alertability |

### 5.2 Example: a simple endpoint becomes an architecture

Requested change: add a liveness endpoint that reports whether the process responds.

Potentially bloated implementation:
```python
class HealthResponseFactory:
    def create(self):
        return {'status': 'ok'}

class HealthService:
    def check(self):
        return HealthResponseFactory().create()

class HealthController:
    def execute(self):
        return HealthService().check()

@app.get('/health')
def health():
    return HealthController().execute()
```
Adequate implementation:
```python
@app.get('/health')
def health():
    return {'status': 'ok'}
```
This is liveness, not readiness. If readiness must check dependencies, implement a separate endpoint with bounded checks and appropriate failure status. Follow existing router and response conventions rather than forcing this exact layout.

### 5.3 Example: duplicate helpers and parallel implementations

An agent adds `utils/retry_v2.py` even though `core/retry.py` already implements the required retry policy. This creates two sources of truth for retry limits and exception handling.

Solution: inspect existing behavior and callers, reuse or narrowly extend the original helper if appropriate, migrate callers only when required, and test the shared policy. Do not merge helpers with genuinely different retry semantics.

### 5.4 Example: silent fallbacks hide LLM failures

Before:
```python
async def answer(prompt):
    try:
        return await primary.generate(prompt)
    except Exception:
        try:
            return await secondary.generate(prompt)
        except Exception:
            return 'Unable to answer'
```
Problems: programming bugs and authentication failures are treated like transient failures; fallback can change privacy, cost and quality properties; the final string may be mistaken for a successful answer.

After (illustrative adapter contract):
```python
async def answer(prompt):
    return await primary.generate(prompt)
```
If fallback is required, catch only documented eligible provider errors, enforce a total deadline and budget, record provider selection, and propagate an explicit failure when recovery fails. Do not send sensitive data to another provider without authorization. The minimal example assumes error translation and timeouts are handled at appropriate boundaries.

### 5.5 Example: agentic workflow bloat

Before: a simple document summarization task uses a planner agent, researcher agent, critic agent and manager agent, each with multiple model calls.

After: extract text, invoke a summarization model, validate the output schema, and return the result. Add chunking for context limits or a review step for demonstrated quality needs.

Measure task accuracy, latency, token consumption, cost per successful request and failure rates on representative inputs. Compare against a baseline before adding agents. Extra calls are justified only when their measured or required benefit outweighs their cost and risk.

### 5.6 Example: tests that create false confidence

Before:
```python
def test_service(mocker):
    service = mocker.Mock()
    service.run.return_value = 'ok'
    assert service.run() == 'ok'
```
This tests the mock configuration, not the implementation.

After, for the actual FastAPI liveness endpoint:
```python
from fastapi.testclient import TestClient
from app.main import app  # adapt to the actual project layout

client = TestClient(app)

def test_health():
    response = client.get('/health')
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}
```
Mock external services where needed, but execute the real code under test. Include failure cases, not only happy paths.

### 5.7 Agent workflow: prevent bloat before generation

1. State the exact requirement and acceptance criteria.
2. Ask the agent to inspect existing implementation, tests and dependencies.
3. Identify the smallest coherent change and affected files.
4. Require justification for new dependencies, abstractions and public APIs.
5. Implement in small reviewable increments.
6. Run targeted tests and relevant broader checks.
7. Review the diff, including lockfiles, configuration and generated files.
8. Remove unjustified additions without weakening required behavior.

### 5.8 Reusable coding-agent instruction

Copy into a repository instruction file such as `AGENTS.md` or `CLAUDE.md`, adapting to your agent and project:

```text
## Implementation discipline
- Inspect existing code, conventions and tests before editing.
- Implement only the requested behavior and necessary supporting changes.
- Prefer the simplest maintainable solution satisfying all requirements.
- Reuse existing utilities when their semantics match; do not create parallel implementations.
- Do not introduce speculative features, wrappers, factories, interfaces,
  configuration flags, compatibility layers or dependencies without justification.
- Preserve security, validation, error semantics, observability and public contracts.
- Do not silently swallow exceptions or introduce undocumented fallback behavior.
- Bound retries, model calls, timeouts and agent loops where applicable.
- Avoid unrelated refactors, formatting churn and redundant comments.
- Add meaningful behavioral and regression tests; do not weaken existing tests.
- Ask before materially expanding scope or introducing architectural changes.
- Report changed files, rationale, verification results and unresolved risks.
- Never claim a test passed unless it was actually executed successfully.
```

### 5.9 Reusable AI code-review prompt

```text
Review the current diff for unnecessary complexity. Do not modify files yet.
Inspect the repository and identify existing implementations before suggesting changes.
For each finding report:
1. File and line range, with concrete evidence.
2. Type of bloat and the requirement it allegedly serves.
3. Why the implementation is unnecessary or disproportionate.
4. Smallest safe alternative and expected benefit.
5. Behavioral, security, compatibility and operational risks of removal.
6. Tests or measurements needed to verify equivalence.
Classify each finding as confirmed, likely, or uncertain.
Distinguish necessary production safeguards from genuine bloat.
Prioritize high-maintenance and high-runtime-cost findings over stylistic issues.
Do not invent callers, benchmarks, requirements or test results.
```

### 5.10 Diff review commands

```bash
git status --short
git diff --stat
git diff
git diff --cached
git diff --check
```
`git diff` alone omits staged and untracked changes. Inspect those separately. Compare against the intended base branch for a full feature review. For Python projects with these tools already installed:

```bash
ruff check .
pytest -q
```
Static analysis can find unused imports and some unreachable code, but cannot determine whether an architecture is justified. Optional dead-code and dependency analyzers produce candidates, not proof. Review findings before automated removal.

## 6. Safe refactoring process

1. Establish required behavior, contracts and non-functional requirements.
2. Identify candidate bloat using code review, call sites, tests and profiling.
3. Establish a baseline: test results and relevant performance measurements.
4. Add characterization tests for important behavior that lacks coverage.
5. Make one coherent simplification at a time.
6. Run tests and compare behavior, failure semantics and relevant measurements.
7. Review changes with maintainers; document intentional tradeoffs.

Do not delete code solely because it appears unused, and do not perform broad refactors inside unrelated feature changes without agreement.

## 7. Metrics and engineering judgment

| Signal | What it may reveal | Limitation |
|---|---|---|
| Lines changed per feature | Scope expansion | Large legitimate changes exist |
| Cyclomatic complexity | Branch-heavy functions | Low complexity does not prove good design |
| Dependency count and size | Supply-chain and deployment burden | A useful dependency may replace much custom code |
| Call depth and indirection | Difficult navigation | Layers may enforce important boundaries |
| Change coupling | Simple changes touch many modules | Cross-cutting requirements may be legitimate |
| Latency, tokens and cost | Runtime bloat in AI workflows | Compare equivalent quality and workload |
| Test coverage | Untested paths | Coverage does not establish assertion quality |

There is no universal threshold for acceptable line count, number of classes or dependencies. Use metrics as investigation signals, not quotas.

## 8. Principles and final checklist

- **KISS:** choose the simplest adequate design.
- **YAGNI:** avoid speculative features.
- **DRY:** consolidate shared knowledge, not merely similar syntax.
- **AHA:** avoid hasty abstractions.
- **SRP:** organize around coherent responsibilities and reasons to change.
- **Separation of concerns:** isolate genuinely different responsibilities.

Before merging, ask:
- [ ] Does every new component serve an identified requirement?
- [ ] Did we reuse appropriate existing code?
- [ ] Are dependencies and configuration justified?
- [ ] Are failure behavior, security and observability preserved?
- [ ] Are tests meaningful and actually executed?
- [ ] Are unrelated changes excluded?
- [ ] Is the solution understandable to another engineer?
- [ ] Are additional LLM calls and infrastructure justified by evidence or requirements?

**The goal is to minimize unjustified complexity, not to minimize code.**

---
Scope note: examples are illustrative Python snippets, not a tested standalone application. Adapt imports, provider error types, architecture and verification commands to the actual repository. No universal numerical bloat thresholds are assumed.
