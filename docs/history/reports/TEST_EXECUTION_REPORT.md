# Execution verification — 19 November 2026

Scope: local working tree at e9726a6 plus the Stage 4 diff. Host Python 3.12.2, Node.js v22.19.0, and Docker Engine 29.8.0. Only the labeled disposable Stage 4 application stack was started. Its ports were checked before startup, its cluster identity verified, and its named volumes retained after shutdown.

| Command or check | Result | Evidence and limit |
|---|---|---|
| frontend: npm run type-check; npm run lint | PASS, exit 0 | Both local quality gates passed |
| frontend: npm test -- --pool=threads --maxWorkers=2 | PASS, exit 0 | 209 passed, 1 opt-in connected test skipped |
| backend: .venv/Scripts/python -m ruff check and format --check over backend and ../scripts | PASS, exit 0 | Lint passed and 468 files formatted |
| backend: .venv/Scripts/python run_offline_tests.py | PASS, exit 0 | 1,361 passed, one declared DB-only deselection, 14 guards passed separately |
| frontend: npm audit --omit=dev --json | PASS, exit 0 | Registry reported 0 production npm advisories; dev, Python and image dependencies are not covered |
| scripts/stage4_ops.py infra, start, ui | PASS, exit 0 | Separate DB verified. Search anonymous/invalid 401, app 200, prohibited scopes 403. API health, ready and metrics 200. UI healthy |
| scripts/verify_final_image.py | PASS, exit 0 | TLS settings parse, non-root UID 10001, CPU runtime, frontend login 200 and proxy invalid login 401 |
| scripts/stage4_ops.py stop | PASS, exit 0 | Disposable project stopped; named volumes retained |
| Shared search loopback probe | FAIL security expectation | Read-only anonymous GET returned 200. No shared writes |
| GitHub branch protection read | PASS | Both status checks are required, strict freshness enabled and admin enforcement enabled |
| Hosted CI | NOT TESTED | No run on current untracked workflow |
| Full guarded regression/security on current diff | NOT TESTED | Stage 3 unfiltered results preserved; Stage 4 reran connected/lifecycle and targeted regression |
| Live provider acceptance | BLOCKED | Pending quota and authorization; preserved prior gate failure remains |
| Dev/Python/image advisory scans, release restore, full browser coverage | NOT TESTED | No evidence claimed in this follow-up |

Earlier container builds, security checks, runtime failure/recovery, authenticated RAG, guarded acceptance and synthetic browser finalization remain supported by the Stage 2–4 test reports. This run reused the retained pinned images and did not independently rebuild them or perform a fresh browser-based clinical workflow. Smoke verified TLS configuration parsing; it did not demonstrate an end-to-end TLS database connection.

## Historical test execution — 17 November 2026

# Test execution report

Date: 17 November 2026. Host: Windows, Python 3.12.2, Node 22.19.0, npm 10.8.3. Working directory: `C:\Users\USER\Downloads\Mediflow`.

No test command used the legacy schema fixture except where noted as deliberately avoided. No LLM request was sent. No migration ran.

## Environment at the start

| Port | State | Identity established |
|---|---|---|
| 3000 | Closed, then used by `next dev` | Frontend only |
| 5432 | Listening, process `postgres` | Not queried. Not used |
| 5543 | Listening | `mediflow_test`, PostgreSQL 16.15, Alembic `5a1f8c3b7d29`, no clinical tables in `public` |
| 5545 | Listening | `mediflow_recovery`, PostgreSQL 16.15, Alembic `5a1f8c3b7d29`, 27 public tables |
| 5560 | Closed | Acceptance database from the closeout guide was not available |
| 6333 | Listening | Qdrant ready, collection `mediflow_knowledge`, 43 points |
| 8000 | Closed | API not started |
| 9200 | Listening | Elasticsearch `docker-cluster`, yellow, index count 43 |
| 9000 | Closed | SonarQube not running |

`docker version` failed: the Docker Linux engine pipe was not present. The listening data services were not started by this audit.

`backend/.env` selects the recovery database, Groq, and `openai/gpt-oss-120b`. `LLM_LIVE_TESTS` and `EVALUATION_LIVE` are false. A non-empty provider key is configured and was not printed.

## Frontend

Commands, from `frontend`:

```text
npm.cmd run type-check
npm.cmd run lint
npm.cmd test -- --pool=threads --maxWorkers=2
npm.cmd run build
```

| Command | Classification | Result |
|---|---|---|
| `tsc --noEmit` | PASS | Exit 0 |
| `eslint .` | PASS | Exit 0 |
| Vitest | PASS | 12 files passed, 1 file skipped, 209 tests passed, 1 skipped, 106.99s |
| First `next build` | FAIL | Compiled, typechecked, and generated 29 pages, then `SecurityFatalError` for Next.js 16.4.3. Exit 1 |
| Second `next build` | PASS | Exit 0. Same Next.js version. Route table included static `/login` and dynamic dashboard routes |

The skipped test is `frontend/tests/transport-postgres.integration.test.ts`, gated on `MF25_CONNECTED`. Classification for that one test: NOT TESTED, because the variable was unset. It is not a failure.

Vite warned that `vitest.config.ts` uses ESM loaded as CommonJS. The suite still passed.

## Browser

`npm run dev -- --hostname 127.0.0.1 --port 3000`.

| Step | Classification | Observed |
|---|---|---|
| Open `/login` | PASS | Heading, email, password, and Sign in rendered. Title `MediFlow` |
| Submit a synthetic email with the API down | PASS for the error path | Alert: "The sign-in service could not be reached. Your session has not been cleared. Try again later." Button returned from "Signing in…" |
| Open `/dashboard` with no cookie | PASS | Redirected to `/login?from=%2Fdashboard` |
| Authenticated dashboard, forms, and responsive pass | NOT TESTED | API was not started |

The first dev server exited 1 after a few requests because of the same Next.js security gate. It was restarted, and the dashboard redirect was observed on the second process.

## Backend offline tests

Command shape: `python -m pytest --noconftest -p no:cacheprovider` from `backend`, with `APP_ENV=test`, empty provider key in that process, live flags false, and traffic controls disabled for the process. The launcher is `audit/2026-11-17/execution/run_offline_pytest.py`. JUnit: `audit/2026-11-17/execution/offline-pytest.xml`.

Deselected on purpose, because it needs the database fixture:

`tests/security_adversarial/test_documentation_trust_boundary.py::test_L_authorization_rejects_other_encounter_before_grounding`

| Result | Classification |
|---|---|
| 1,295 passed | PASS |
| 1 deselected | NOT TESTED, database fixture required |
| 3 errors | FAIL as invoked, then reclassified below |
| 18 warnings | Non-failing Starlette deprecations |
| Duration | 288.19s |

The three errors were `fixture 'phase12_external_transport_guard' not found` in `phase12_e2e/test_acceptance_guards.py`. The closeout command for that file loads `-p phase12_e2e.fixtures`. Re-run:

```text
.venv\Scripts\python.exe -m pytest --noconftest -p phase12_e2e.fixtures -p no:cacheprovider -q phase12_e2e/test_acceptance_guards.py
```

| Result | Classification |
|---|---|
| 14 passed in 2.08s | PASS |

Combined product result for this selection: **1,298 passed, 1 not tested, 0 remaining product failures.** The first three errors were a harness omission, not an application defect.

## Other checks

| Command | Classification | Result |
|---|---|---|
| `ruff check .` | PASS | All checks passed |
| `ruff format --check .` | FAIL | `phase12_e2e/rebuild_synthetic.py` would be reformatted. 450 files already formatted |
| `python -m pip check` | PASS | No broken requirements |
| `npm audit` | BLOCKED | No JSON was written after several minutes. The process was stopped |
| Pylint | NOT TESTED | Not run this session |
| `phase12_e2e.run` connected, security, regression | NOT TESTED | Would write to acceptance or protected storage. Port 5560 was closed. Port 5543 has no clinical tables |
| Application import lifespan | NOT TESTED | `GraphRuntime.create` calls checkpoint setup |
| Live evaluation CLI | NOT TESTED | Would call the configured provider |

## Read-only database evidence

`audit/2026-11-17/execution/readonly_probe.py` and `schema_inventory.py` set `default_transaction_read_only` and printed names and counts only.

Recovery row counts: users 2, patients 2, encounters 1, intake records 1, audit events 4, and zero clinical documents, appointments, proposals, medications, files, invoices, counselling sessions, workflow executions, and public checkpoints.

## Coverage

This run did not collect coverage percentages. Passing unit tests are not a coverage measurement. Large unselected modules include MCP concurrency, orchestration durability against Postgres, and the full guarded regression.
