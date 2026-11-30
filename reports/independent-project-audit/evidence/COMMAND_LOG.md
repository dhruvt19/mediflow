# Command and execution log

All times local (Asia/Kolkata), 2026-11-26. Host: Windows 11, 8 logical CPUs, Docker Desktop (8 GiB).
Toolchain observed: Python 3.12.2 (project pins 3.12.16), Node v22.19.0 (project pins 22.23.5), npm 10.8.3 (CI uses 10.9.9), Docker 29.8.0, Compose v5.5.1. Backend venv: torch 2.14.0 (Linux canonical: 2.15.0+cpu).

| # | Command (cwd) | Exit | Duration | Result / evidence file |
|---|---|---|---|---|
| 1 | `git status/branch/log/diff` (root) | 0 | — | 11 modified, 5 untracked paths; branch `codex/stage-2-evidence-closeout` @ 9579ca9 |
| 2 | `.venv/Scripts/python run_offline_tests.py --junitxml … --cov=app` (backend) | 0 | 457 s | **1,442 passed, 1 deselected**; guard suite 14 passed; statement coverage 68.13 % of 17,227 statements. `backend-offline-tests.log`, `backend-offline-junit.xml`, `backend-offline-coverage.json` |
| 3 | `npm ci --ignore-scripts` (frontend) | 0 | 235 s | lockfile md5 unchanged `97810247…` |
| 4 | `npm audit --audit-level=low` | 0 | 15 s | 0 vulnerabilities |
| 5 | `npx --no-install next typegen` | 0 | 13 s | — |
| 6 | `npm run type-check` | 0 | 18 s | tsc clean |
| 7 | `npm run lint` | 0 | 42 s | eslint clean |
| 8 | `npm test -- --pool=threads --maxWorkers=2` | 0 | 79 s | **13 files, 213 tests passed** (`frontend-junit.xml`) |
| 9 | `npm run build` | 0 | 38 s | Next 16.4.6 production build, 29 static pages + dynamic routes |
| 10 | `ruff check` / `ruff format --check` (backend + scripts) | 0 / 0 | — | clean, 520 files formatted (`backend-static.log`) |
| 11 | `mypy --config-file pyproject.toml` (configured gate) | 0 | — | 4 files only, clean |
| 12 | `mypy app` (whole backend, default and `--strict`) | 1 | — | **316 errors in 85 files** (`backend-mypy-wholeapp.log`) |
| 13 | `python -m phase12_e2e.ephemeral_environment --suite transport` | 0 | 57 s | 1 passed (real Next proxy ↔ PostgreSQL) |
| 14 | same, `--suite connected/lifecycle/security` with evidence dir outside `reports/ci` | 1 | ~100 s each | Provisioning refused by `prepare_models.integrity_report_path` (evidence must be under `reports/ci` or `audit/stage-2`). Harness restriction, re-run below. |
| 15 | `python -m app.usage_controls status` (read-only) | 0 | — | developer quota store: 3 leases, all `uncertain=true, expired=true` (expired 2026-11-04 ×2, 2026-11-18) |
| 16 | `ephemeral_environment --suite connected` (evidence under `reports/ci/independent-audit`) | 0 | 367 s | connected **28 passed**, RAG SDK plumbing **5 passed**; corpus 20 docs → 43 chunks in both stores |
| 17 | `ephemeral_environment --suite lifecycle` | 0 | 200 s | **23 passed** |
| 18 | `ephemeral_environment --suite security` | 0 | 302 s | **199 passed** |
| 19 | Audit harness `legacy_db_tests.py` (owned tmpfs Postgres; 96 `tests/` files not in any CI selection) | 1 | 594 s | **1,303 tests: 1,295 passed, 2 failed, 6 skipped** (`legacy-db/legacy-db.xml`) |
| 20 | Re-run of `test_traffic_postgres_replay_concurrent_duplicates_and_budget_rollback` ×5 + diagnostic copy | 1 | ~6 s each | 5/5 fail with 409 `idempotency_key_replay_in_progress`; root cause: both sessions bound to the fixture's single shared connection (test defect) |
| 21 | Orphan harness: `test_instruction_workflow.py` with `phase12_e2e.fixtures` + RAG | 0 | 54 s | **1 passed** (fails without RAG services) |
| 22 | `live_stack.py up` (Postgres 16 volume, ES 8.19.3 auth, Qdrant 1.19.1 JWT RBAC, random 4xxxx ports, label `independent-audit`) | 0 | ~60 s | provisioned |
| 23 | `alembic upgrade head` / `alembic check` / `downgrade base` / `upgrade head` | 0/0/0/0 | 4 s | 19 revisions; no model drift detected; full reversibility |
| 24 | `python -m app.usage_controls initialize` (audit-only store; caps 60 provider calls/day, concurrency 2/1) | 0 | — | — |
| 25 | `python -m app.rag.cli ingest` | 0 | 44 s | 20 documents, 43 chunks, Qdrant + ES OK, no partial failure |
| 26 | `uvicorn app.main:app --port 8765 --no-proxy-headers` (LLM key blank) | — | — | health/ready/knowledge-health 200 |
| 27 | `probe_a.py` (auth, RBAC, CRUD, RAG, idempotency, appointments, billing races, files, security, latency) | 0 | ~6 min | `live/probe-a-results.json`, `live/probe-files.json`, `live/perf-pooled.json` |
| 28 | Second backend on :8766 with `TRAFFIC_CONTROLS_ENABLED=false` (controlled throughput comparison) | — | — | health 488 req/s (off) vs 242 req/s (on) at concurrency 20 |
| 29 | Backend restarted with developer LLM config (Groq `openai/gpt-oss-120b`) on audit data stores | — | — | ready |
| 30 | `probe_b.py` B1/B2/B3/B5/B6/B7/B8 + interview loop | mixed | ~10 min | `live/probe-b-results.json`, `live/probe-b8-interview.json` |
| 31 | `diag_provider.py inject|cdiff` (in-process app; records provider HTTP status, finish_reason, content) | 0 | ~2 min each | `live/diag-provider-*.json` |
| 32 | `docker restart` audit Postgres; backend restart; resume paused workflow | 0 | 3 s | row counts identical; workflow resumed → completed (`live/durability.json`) |
| 33 | Production frontend (`node .next/standalone/server.js`, :3765) + built-in browser (Chromium) | — | — | login, dashboard, encounter review/approve, patients (XSS), cross-patient invoice URL, tablet 768 px |
| 34 | Backend :8767 with `LLM_TIMEOUT_SECONDS=0.05` (lease lockout demonstration on audit store) | — | — | `live/lease-lockout-demo.json` |
| 35 | `python -m app.rag.cli evaluate --k 1/3/5` | 0 | — | `live/rag-golden-eval-k{1,3,5}.txt` |
| 36 | Frontend `type-check`, `lint`, `test` on final HEAD `616edc4` | 0/0/0 | ~3 min | 213 passed (`frontend-pipeline-head.log`) |
| 37 | `python -m unittest discover -s scripts` ; `scripts/check_pylint_baseline.py` | 0 / 0 | — | 36 passed; pylint PASS, 73 tracked diagnostics, 0 new |
| 38 | `live_stack.py down` + process stop | 0 | — | all `independent-audit` containers/volume removed; shared services and developer quota store (3 leases) unchanged |

Live provider usage (audit store counter): **31 attempts** charged (25 HTTP 200, 6 provider rate-limit failures), ≈100k tokens; cap was 60.
