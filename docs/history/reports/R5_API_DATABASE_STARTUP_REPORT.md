# R5 — API Database Startup Report

**Date:** 2026-11-17 · **Status:** PASS · **Protected 5543 used:** no

## 1. Outcome

The API now runs against a new disposable PostgreSQL instance on `127.0.0.1:5561` and refuses to start against a wrong, un-migrated or unreachable database before any schema change. `/api/v1/ready` now reports database availability: it returns 503 while the database is down and 200 again once it returns, while `/api/v1/health` stays 200 throughout. No existing container, volume or `.env` file was changed.

## 2. Startup DDL inventory

| Path | Runs at API startup? | Writes schema? | Guard |
|---|---|---|---|
| `Base.metadata.create_all` | No (tests only) | Yes | R1 pytest guard |
| Alembic `upgrade` | No (operator command) | Yes | R1 Alembic online guard |
| `PostgresSaver.setup()` in `GraphRuntime.create` | **Yes** | Yes: creates 4 `checkpoint*` tables, idempotent | R1 guard, plus the new pre-flight below |
| `RagRuntime.create` | Yes | No: client construction only. `ensure_ready()` (index creation) runs only during ingestion. | — |
| `MediFlowMcpRuntime.create` | Yes | No | — |
| Usage-control store | No: operator command `python -m app.usage_controls initialize` | Local SQLite only. It refuses to replace an existing store. | — |

## 3. Safeguards added

| File | Change |
|---|---|
| `backend/app/db/startup.py` (new) | `verify_database_at_head()` runs before any startup DDL. (1) It refuses protected ports through the R1 guard, before connecting. (2) It connects in autocommit mode with a 5 s timeout and only reads (`SHOW` and `SELECT`). (3) It requires `alembic_version` to equal this build's head (`5a1f8c3b7d29`). (4) It returns a `DatabaseIdentity` (target `host:port/db`, server version, `system_identifier`, revision). Driver errors are replaced with a credential-free message (`from None`). |
| `backend/app/main.py` | `lifespan` calls the pre-flight first and logs the identity. The API never migrates on startup. |
| `backend/app/orchestration/runtime.py` | `GraphRuntime.database_ready()` gets a pooled connection within 2 s and runs `SELECT 1`. |
| `backend/app/api/v1/endpoints/health.py` | `/ready` checks the database first (503 `database_unavailable`), then the existing usage-control check, unchanged. |
| `backend/app/core/exceptions.py` | `DatabaseUnavailableError` (503). |
| `backend/app/core/logging.py` | Four allow-listed, credential-free fields: `database_target`, `schema_revision`, `server_version`, `system_identifier`. Without them the privacy formatter dropped the refusal reason, leaving only a bare `ERROR`. |
| `backend/tests/test_database_startup.py` (new) | 11 offline tests. They cover: protected port refused with no connection attempt; identity at head; unprivileged role tolerated; wrong revision ×3 (no table, old revision, empty table); unreachable database without credential leak; refusal visible in structured logs; `/ready` 200, `/ready` 503 with `/health` 200, and no runtime keeping the old contract. |

Test and lab harnesses (`tests/conftest.py`, `phase12_e2e`) replace `lifespan`, so they never run the pre-flight. Their behaviour is unchanged.

## 4. Disposable environment

| Item | Value |
|---|---|
| Container | `mediflow-stage2-e2e-20261117` (new), label `com.mediflow.purpose=stage2-disposable-synthetic` |
| Image | `postgres:16-alpine` (`sha256:cf78e766…0685`, already present locally) |
| Volume | `mediflow_stage2_e2e_20261117` (new, labelled) |
| Port | `127.0.0.1:5561` only (checked free before creation) |
| Database | `mediflow_stage2`, role `stage2_synthetic`, random 48-hex password |
| Server identity | PostgreSQL 16.15, `system_identifier` **7709041482792194082** (differs from every other instance) |
| Schema | Alembic `5a1f8c3b7d29 (head)`, 27 public tables after startup |
| Credentials | Only in `audit/2026-11-17/stage2/.disposable-db.env` (git-ignored, never printed) |
| API configuration | Process environment only, via `audit/2026-11-17/stage2/start-api.ps1`. It loads the env file, refuses any URL that isn't `@127.0.0.1:5561/mediflow_stage2`, and forces `LLM_API_KEY=""`, `APP_ENV=development`, usage controls on with a new synthetic key secret, an isolated usage store, and an isolated file store. |

## 5. Executed evidence

All probes were made against the live process on `127.0.0.1:8000`. Log lines come from `audit/2026-11-17/stage2/api*.log`.

| # | Scenario | Result |
|---|---|---|
| 1 | Start the API on the empty, un-migrated database | Exit 3. Log: `database.startup.refused`, `schema_revision_mismatch`, `no Alembic revision`. **0 tables created** (no checkpointer DDL). Password absent from the log. |
| 2 | `alembic upgrade head` on 5561 only | `5a1f8c3b7d29 (head)` |
| 3 | Start the API | Log: `database.startup.verified`, target `127.0.0.1:5561/mediflow_stage2`, revision `5a1f8c3b7d29`, server 16.15, sysid `7709041482792194082`. Checkpoint tables created on 5561 only. |
| 4 | Usage controls on, store not yet initialized | `/ready` 503 `usage_controls_unavailable` (fail-closed as designed). `/health` 200. |
| 5 | `python -m app.usage_controls initialize` (new isolated store) | `{"enabled": true, "leases": []}` |
| 6 | Healthy | `/health` 200. `/ready` 200 `{"database":"ready","usage_controls":"ready","enforcement_scope":"single_host"}` |
| 7 | Disposable database stopped | `/health` 200. `/ready` **503 `database_unavailable`** in 5–20 ms (twice). |
| 8 | Database started again | `/ready` 200 (first cycle within 4 s; second cycle after ~15 s of pool reconnect backoff) |
| 9 | Start a second API instance while the database is down | Exit 3 after ~13 s. Log: `database.startup.refused`, `database_unreachable`. No credentials logged. |

Offline: `tests/test_database_startup.py` plus `tests/test_operational_observability.py` gave 24 passed. Ruff is clean on all changed files. Pylint on the changed modules is 9.90/10; the two remaining warnings (`app` redefined in `main.py`) predate this change.

## 6. Safety

- 5543 fingerprint before R5: catalog MD5 `15f767d049a7af34ea3f2bb042df3b9f`, inserted, updated and deleted all 0. Identical to Stage 1.
- I stopped only processes that I had started, and only my own disposable container.
- The dev `.env` targets the recovery database (5545). It was not edited and not used.
- `.env` also holds a live LLM key. The Stage 2 API process overrides it with an empty value, so any documentation step fails closed (`llm_not_configured`) instead of calling the provider.

## 7. Remaining

- Readiness recovery depends on psycopg-pool's reconnect backoff (observed up to ~15 s). That is acceptable for a probe, and it is documented here.
- `docker-compose.yml` still has no API service with a database health dependency. Out of scope.
- SonarQube still listens on `0.0.0.0:9000`. The Stage 1 Compose change to `127.0.0.1` only takes effect once that container is recreated, which needs approval.
