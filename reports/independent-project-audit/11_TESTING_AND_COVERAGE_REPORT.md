# 11 — Testing and Coverage Report

## 1. Inventory and execution

| Suite | Location | Discovered | Executed by audit | Passed | Failed | Skipped | Dependencies | In CI? |
|---|---|---|---|---|---|---|---|---|
| Backend offline selection | `backend/offline-tests.json` (49 `tests/` files + `phase12_e2e/test_p0_unit.py`) | 1,443 | 1,442 (+1 deselected by manifest) | **1,442** | 0 | 0 | none (DB URL points at closed port 9) | Yes |
| Offline guard suite | `phase12_e2e/test_acceptance_guards.py` | 14 | 14 | **14** | 0 | 0 | none | Yes |
| Legacy DB-backed tests | 96 `tests/**` files outside every CI selection | 1,303 | 1,303 | **1,295** | 2 | 6 | owned tmpfs PostgreSQL | **No** |
| Acceptance: connected | `phase12_e2e/test_connected.py` + 3 unit files | 28 | 28 | **28** | 0 | 0 | Postgres + ES + Qdrant + real models | Yes |
| Acceptance: RAG plumbing | `test_rag_integration.py`, `test_knowledge_agent_rag_integration.py` | 5 | 5 | **5** | 0 | 0 | ES + Qdrant | Yes |
| Acceptance: lifecycle | `phase12_e2e/test_lifecycle.py` + unit | 23 | 23 | **23** | 0 | 0 | Postgres + RAG | Yes |
| Acceptance: security | `phase12_e2e/test_security_*.py`, `test_p0_unit.py` | 199 | 199 | **199** | 0 | 0 | Postgres + RAG | Yes |
| Acceptance: transport | `tests/test_mf25_transport_integration.py` (real Next proxy ↔ Postgres) | 1 | 1 | **1** | 0 | 0 | Postgres + Node | Yes |
| Orphan (re-run correctly) | `tests/security_adversarial/test_instruction_workflow.py` | 1 | 1 | **1** | 0 | 0 | phase12 fixtures + RAG | **No** |
| Repository scripts | `scripts/test_*.py` | 36 | 36 | **36** | 0 | 0 | none | Yes |
| Frontend unit/component | `frontend/tests/*.test.ts(x)` (13 files) | 213 | 213 | **213** | 0 | 0 | jsdom, mocked fetch | Yes |
| Live LLM test | `tests/test_llm_live.py` | 1 | 0 | — | — | 1 (requires live flags) | provider | No |
| Workflow recovery harness | `backend/workflow_recovery_tests/` | — | not run | — | — | — | Docker fault injection | No |

**Totals executed in this audit:** 3,265 test executions — **3,257 passed, 2 failed, 6 skipped** (skips are RAG/live-LLM tests in the legacy harness that require services provided by other suites; their equivalents passed in the connected suite) plus 1 manifest-deselected case.

### The two failures

1. `tests/test_traffic_integration.py::test_traffic_postgres_replay_concurrent_duplicates_and_budget_rollback` — fails 5/5. **Test defect:** both "concurrent" request sessions are created from `db_session.get_bind()`, which in `tests/conftest.py` is the single SAVEPOINT connection; the second INSERT therefore sees the first's uncommitted placeholder and gets an immediate `IntegrityError` → 409 `idempotency_key_replay_in_progress`. The product behaves correctly over real connections (live probe: both concurrent requests 201 with the same id).
2. `tests/security_adversarial/test_instruction_workflow.py::…` — fails under the legacy conftest because it needs the `phase12_storage` fixture and live RAG; **passes** when run with `-p phase12_e2e.fixtures` and fresh RAG services. It is in no CI selection (orphan).

## 2. Coverage

Statement coverage of `app/` from the offline selection only: **68.1 %** (11,736 / 17,227). Lowest-covered production modules in that run (they are exercised by the DB suites that CI does not run, or by acceptance suites without coverage instrumentation):

| Module | Coverage (offline) |
|---|---|
| `app/rag/cli.py`, `app/rag/evaluation.py` | 0 % |
| `app/services/workflow_orchestration_service.py` | 15.7 % |
| `app/services/patient_intake_service.py` | 18.1 % |
| `app/rag/parsing.py`, `app/rag/filters.py` | 21–22 % |
| `app/services/workflow_action_service.py` | 26.9 % |
| `app/repositories/{invoice,encounter,patient,appointment}_repository.py` | 27–32 % |
| `app/mcp/gateway.py`, `app/mcp/client.py` | 28–31 % |

No combined coverage report across suites exists in the repository or CI; critical-path coverage therefore cannot be stated as a single number. Frontend coverage is not collected.

## 3. Assertion quality and mocking

* **Backend offline tests** are numerous and specific (grounding lexicons, schemas, validators, budgets). Many use `FakeLlmClient`/mock transports — appropriate for unit scope but they **cannot detect AUD-001** because the fakes return already-grounded or hand-written content; no test replays a real provider response through grounding.
* **Legacy DB tests** use a shared-connection SAVEPOINT harness. Strength: isolation; weakness: commit-boundary bugs are invisible (e.g. read-audit rows never committed — AUD-007 — pass in tests because the session is never closed), and genuine concurrency cannot be tested (failure 1 above).
* **Acceptance suites** use real Postgres/ES/Qdrant and real models but `FakeLlmClient` for generation (provider-free by design).
* **Frontend tests** mock `fetch` with hand-written fixtures; types are hand-written (`lib/types.ts`); there is no OpenAPI contract test and no browser E2E (Playwright/Cypress). Pages, route handlers, `proxy.ts`, CRUD forms and the document workflow are untested.
* **Evaluation harness** (`app/evaluation`, 17.7k LOC) mostly scores authored candidate outputs; it is not a model-quality gate (AUD-023).

## 4. Tests that pass with mocks vs real dependencies

| Category | Count (approx.) |
|---|---|
| Pass with mocks only (offline backend + frontend) | 1,442 + 14 + 36 + 213 = 1,705 |
| Pass with real DB (legacy + lifecycle + transport) | 1,295 + 23 + 1 |
| Pass with real DB + search + vector + real models | 28 + 5 + 199 + 1 |
| Require external credentials (live LLM) | 1 (not run); audit exercised the live path manually (31 provider calls) |
| Not executed anywhere in CI | 1,303 legacy + orphan |

## 5. Important features lacking tests

* Real-provider output → grounding → stored draft (AUD-001) — no replay corpus.
* Negative retrieval / no-guideline path (AUD-003).
* Lease expiry / readiness under provider timeouts (AUD-004).
* Retry/backoff behaviour against 429 sequences (AUD-005).
* Commit-boundary audit persistence for read paths (AUD-007).
* Cross-patient reference validation (AUD-013), void/payment race (AUD-012).
* Browser E2E for any journey; accessibility (axe) checks; contract tests.

## 6. Static quality gates (executed)

| Gate | Result |
|---|---|
| `ruff check` / `ruff format --check` | clean (520 files) |
| `mypy` configured gate (4 files) | clean |
| `mypy app` (whole package) | **316 errors / 85 files** (not gated) |
| Pylint baseline gate | PASS — 73 tracked diagnostics, 0 new |
| ESLint / `tsc --noEmit` | clean |
| `npm audit` | 0 vulnerabilities |

## 7. Recommendations

See T-00.2 (bring legacy DB suite into CI, fix the two tests), T-03.1 (replay-based model evaluation with negatives and injections), T-06.2 (contract types + Playwright + axe), and a combined coverage job with a ratchet.
