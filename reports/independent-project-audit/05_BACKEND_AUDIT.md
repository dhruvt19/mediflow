# 05 — Backend Audit

Scope: `backend/app` (≈50k LOC Python incl. 17.7k LOC evaluation package), `alembic/` (19 revisions), Docker/entrypoint. Detailed static review with module inventory, all 89 routes and BE-01…BE-29: [`working-notes/backend_core_static_review.md`](working-notes/backend_core_static_review.md). AI modules: 06.

## 1. Execution evidence

* 1,442 offline + 1,295 legacy-DB + 256 acceptance tests pass (11); Alembic up/down/check clean; live API exercised for every router family (09).
* `ruff` clean; Pylint baseline 73 tracked diagnostics (0 new); **`mypy app` 316 errors in 85 files** — the strict gate covers only 4 files (AUD-034).

## 2. API layer

| Aspect | Assessment |
|---|---|
| Design | Resource-oriented REST under `/api/v1`; consistent pagination (`limit` ≤100, `offset`, `total`); typed Pydantic schemas; versioned prefix |
| Validation | Strong Pydantic validation with redacted error details (`core/validation_errors.py`); payload-size middleware on clinical routes; **headers not validated** (AUD-016: 400-char Idempotency-Key → 500) |
| Status codes | Mostly correct (201/200/403/404/409/413/422); **wrong codes**: workflow start without key → 500 (should be 503), FK violation on nonexistent encounter → 500 (AUD-013), safety violation in proposals → 500 (AUD-042) |
| Error envelope | Uniform `{error_code, message, correlation_id, details}`; no internals leaked (verified) |
| Docs | OpenAPI auto-generated; `/docs` publicly reachable (disable or protect in production) |

## 3. Application architecture

Routers are thin; services own business rules and transactions; repositories encapsulate SQLAlchemy queries; FastAPI dependencies provide sessions/services (`dependencies/`); configuration via pydantic-settings with production secret validation. This is appropriate for the scope — no unnecessary abstraction layers were found. Weak points: two "god" services (`patient_intake_service.py` 1,066 LOC, `workflow_orchestration_service.py` 963 LOC), duplicated authorization rules (AUD-024), and test-safety logic leaking into production startup (AUD-047).

## 4. Reliability

| Aspect | Finding |
|---|---|
| Transactions | Idempotent mutation + audit in one transaction (verified correct); **read-path audits never committed** (AUD-007); LLM calls inside open transactions with advisory locks (AUD-026) |
| Concurrency | Appointment overlap via PostgreSQL `EXCLUDE` (verified 409); payment row-locking correct; **void lacks lock** → payment on void invoice (AUD-012, runtime 1/8) |
| Idempotency | Correct cross-connection replay (verified); keys unscoped per user and retained forever with PHI (AUD-040) |
| Timeouts/retries | LLM timeout 30 s; RAG backend timeout 10 s; retries without backoff (AUD-005) |
| Degradation | Provider unavailable → typed 503 on some paths, 500 on workflow start; RAG unavailable → workflow fails |
| Usage controls | Login/API/AI quotas work; provider lease leak causes permanent lockout and `/ready` 503 (AUD-004) |
| Startup | Refuses to start unless DB at Alembic head (good); needs DDL for checkpoint setup (AUD-047) |

## 5. Security-relevant backend findings

Open registration + weak password policy (AUD-006), audit gaps (AUD-007), admin clinical decisions (AUD-015), cross-patient encounter references (AUD-013), divergent patient access rules (AUD-024), fail-open `APP_ENV` default (AUD-025), body parsing before auth (AUD-019, suspected), unauthenticated `/metrics` and `/knowledge/health` (AUD-028). Verified correct: fully parameterised SQL (SQLi probe returned 0 rows), pinned JWT algorithm with `alg:none` rejected, bcrypt without truncation, non-disclosing 404 scoping, path-safe file storage, no PHI in logs.

## 6. Code quality (PEP 8/257, typing, SOLID)

* PEP 8: enforced by ruff (clean). PEP 257: module/class/function docstrings are disabled in Pylint (`C0114–C0116`); public functions are generally documented but not uniformly.
* Typing: annotations are widespread, but the whole-package mypy run shows 316 errors (108 missing generic parameters, 60 untyped defs, 43 arg-type, 25 attr-defined such as `Result.rowcount`).
* SOLID: single-responsibility violated in the two god services and `fact_assertion.py`; dependency inversion is good for LLM/RAG (protocols + fakes).
* Metrics (static reviewer): 14 functions > 80 lines, 2 classes > 500 lines, 9 broad `except` (all re-raise), 0 TODO/`NotImplementedError`.

## 7. Scores

Implementation 90 · Verified 85 · Production 55.
