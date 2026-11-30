# Stage 1 test results

Date: 17 November 2026. Every result below was executed in this session. Nothing is carried over from the prior audit unless the table says so.

Environment: Windows 10.0.26300, PowerShell. Python 3.12.2 (`backend/.venv`), pytest 9.2.0, SQLAlchemy 2.0.52, psycopg 3.2.13. Node 22.19.0, npm 10.8.3.

## Backend (from `backend/`)

| # | Command | Result |
|---|---|---|
| B1 | `$env:APP_ENV='test'; .venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -q tests/test_database_safety.py` | **Pass**: 28 passed in 24 s |
| B2 | `.venv\Scripts\python.exe -m pytest -p no:cacheprovider --collect-only -q tests/test_health.py` (real `.env.test` → 5543) | **Refused as intended**: exit 4, `ERROR: Refusing to run the pytest create_all/drop_all schema lifecycle: 127.0.0.1:5543/mediflow_test …` |
| B3 | `.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q` (the plain command the audit warned about) | **Refused as intended**: exit 4, same message, 0 tests collected |
| B4 | Database-free selection: the prior audit's file list from `audit/2026-11-17/execution/run_offline_pytest.py`, plus `tests/test_database_safety.py`, same environment and the same `--deselect`, `--noconftest`. JUnit: `audit/2026-11-17/stage1/offline-pytest-stage1.xml` | **Pass**: 1,312 passed, 1 deselected, 18 warnings (Starlette and anyio deprecations), 69 s. That is 1,284 pre-existing tests plus 28 new. The prior audit's 1,284 is its 1,295 passed minus the 11 acceptance-guard tests that ran there |
| B5 | `.venv\Scripts\python.exe -m pytest --noconftest -p phase12_e2e.fixtures -p no:cacheprovider -q phase12_e2e/test_acceptance_guards.py` | **Pass**: 14 passed |
| B6 | `.venv\Scripts\python.exe -c "import tests.conftest"` (the regression-plugin path) | **Pass**: imports. The engine URL still resolves to 5543 for read-validated use |
| B7 | `.venv\Scripts\ruff.exe check .` | **Pass**: all checks passed |
| B8 | `.venv\Scripts\ruff.exe format --check .` | **Fail, pre-existing**: `phase12_e2e/rebuild_synthetic.py` would be reformatted. That is prior audit E-09, untouched. The other 452 files are formatted, including every Stage 1 file |
| B9 | `.venv\Scripts\python.exe -m pylint app/db/safety.py app/orchestration/runtime.py` | **Pass**: 10.00/10 |
| B10 | `python -c "from app.main import app; app.openapi()"` | **Pass**: imports, 68 OpenAPI paths. The lifespan was not run |

## Frontend (from `frontend/`, after the upgrade to 16.4.6)

| # | Command | Result |
|---|---|---|
| F1 | `npm.cmd install --save-exact --no-fund next@16.4.6 eslint-config-next@16.4.6` | Exit 0 |
| F2 | `npm.cmd run type-check` | **Pass**: exit 0 |
| F3 | `npm.cmd run lint` | **Pass**: exit 0 |
| F4 | `npm.cmd test -- --pool=threads --maxWorkers=2` | **Pass**: 209 passed, 1 skipped (`transport-postgres.integration.test.ts` needs `MF25_CONNECTED`). 12 files passed, 1 skipped |
| F5 | `npm.cmd run build`, first invocation | **Pass**: exit 0, no `SecurityFatalError`. Log at `audit/2026-11-17/stage1/next-build-16.4.6.log` |
| F6 | `npm.cmd audit --omit=dev` | **Pass**: 0 vulnerabilities |
| F7 | `npm.cmd audit` | 7 moderate, one dev-only `minimatch` advisory via `typescript-eslint`. Pre-existing, documented in `NEXTJS_UPGRADE_REPORT.md` |
| F8 | npm bulk advisory API for `next` 16.4.3/16.4.5/16.4.6 | 16.4.3 is affected by GHSA-mfr8-8qww-v76h. 16.4.5 and 16.4.6 are clean |

## Browser (production build via `next start`, API not running)

| # | Check | Result |
|---|---|---|
| W1 | `/dashboard` without a cookie | **Pass**: redirected to `/login?from=%2Fdashboard` |
| W2 | Login page renders | **Pass** |
| W3 | Sign-in with synthetic credentials while the API is down | **Pass**: alert "The backend is temporarily unavailable. Try again later." `POST /api/auth/login` returned 503 |
| W4 | `GET /api/protected/doctor` without a cookie | **Pass**: 401 `not_authenticated` |
| W5 | `GET /dashboard/patients` without a cookie | **Pass**: 307 |
| W6 | Valid login, session, post-login navigation, logout, API connectivity, backend 401 for bad credentials | **PASS (closed in Stage 2, 2026-11-17)**, on the Next dev server against a real API on disposable DB 5561, with synthetic users. One gap: the login page ignores `?from=` (F1). Evidence: `R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md`, steps 1 and 10 to 12 |

## Infrastructure and data safety

| # | Check | Result |
|---|---|---|
| I1 | 5543 catalog MD5 before and after | `15f767d049a7af34ea3f2bb042df3b9f` at both points. **Unchanged** |
| I2 | 5543 `tup_inserted`/`tup_updated`/`tup_deleted` before and after | 0/0/0 at both points. **No writes** |
| I3 | 5543 `public` tables | 5 at baseline and 5 at the end |
| I4 | Container count and state | 14 before and 14 after, all still `Up`. **No container created, removed, or restarted** |
| I5 | Volume count | 18 before and 18 after. **No volume created or removed** |
| I6 | Compose config hashes vs running containers | All 4 match. `compose up` would be a no-op |
| I7 | Native `postgresql-x64-17` service | Running before and after. Not touched |
| I8 | Port 3000 | The prior session's dev server was stopped with approval. This session's `next start` was stopped after W1–W5. Free at the end |

## R3 commit snapshots (index exported with `git checkout-index` before each commit)

| ID | Snapshot | Command | Result |
|---|---|---|---|
| C1 | Commit 2 (R1 slice on top of HEAD) | `pytest --noconftest -p no:cacheprovider -q tests/test_database_safety.py`, `APP_ENV=test` | **Pass**: 28 passed. `app.db.safety` was imported from the export |
| C2 | Commit 3 (backend source) | `python -c "import app.main, app.evaluation.cli, app.provision_admin, app.usage_controls"` | **Pass** |
| C3 | Commit 4 (backend tests), B4 selection | Same environment and `--deselect` as B4 | 1,310 passed, 1 skipped, **1 failed as expected**: `test_frontend_backend_policy_contract_is_identical` needs `frontend/lib/billing-policy.json` from commit 5. The skip is `test_evaluation_dimensions.py:665`, a generated run artifact in ignored `backend/data/evaluation/runs/`, which is correct for a fresh checkout |
| C4 | Commit 4, B5 | `pytest --noconftest -p phase12_e2e.fixtures ... phase12_e2e/test_acceptance_guards.py` | **Pass**: 14 passed |
| C5 | Commit 5 (frontend) | `npm run type-check`, then `npm test -- --pool=threads --maxWorkers=2`, with `node_modules` linked from the working tree | **Pass**: tsc exits 0. Vitest 209 passed, 1 skipped |
| C6 | Commit 5, cross-slice contract | `pytest --noconftest -q tests/test_billing_policy.py` | **Pass**: 25 passed |
| C7 | Every commit | `audit/2026-11-17/stage1/scan_staged.py` (reads staged blobs) | 0 literal matches for local secret values in all 8 commits. Pattern hits were fake values only |

Running the prior audit's `run_offline_pytest.py` unchanged reports 3 errors in `test_acceptance_guards.py` (`fixture 'phase12_external_transport_guard' not found`). Its own JUnit (`audit/2026-11-17/execution/offline-pytest.xml`) records the same 3 errors. That runner never loads `-p phase12_e2e.fixtures`, which is why B4 and B5 run the file separately. This is not a regression.

## Not run, and why

| Item | Reason |
|---|---|
| Database-backed legacy pytest suite | `.env.test` targets protected 5543. Needs a disposable `TEST_DATABASE_URL` (Stage 2 R5/R13) |
| API startup (`uvicorn`) and authenticated CRUD | The lifespan runs `PostgresSaver.setup()` on its database. That is Stage 2 R5 |
| `phase12_e2e.run` lifecycle, connected, security, and regression suites | They write and clean up rows on 5543. Not needed to prove the guard, and avoided to keep 5543 at zero writes |
| RAG retrieval query, LLM call, agent initialization | No live provider call is approved (R15). A retrieval query against the indexes is Stage 2 R10. Qdrant and Elasticsearch were checked read-only: up, version-matched, and holding their collections |
| Alembic offline (`--sql`) mode | Intentionally unguarded. It does not connect |
