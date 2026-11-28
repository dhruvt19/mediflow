# 03 — Environment and Execution Report

Every claim here is backed by a command in [`evidence/COMMAND_LOG.md`](evidence/COMMAND_LOG.md) and the raw artefacts in `evidence/`.

## 1. Host and toolchain

| Item | Project pin | Observed on audit host | Impact |
|---|---|---|---|
| OS | Linux amd64 (canonical, hosted CI) | Windows 11 Home 10.0.26300 | Native Windows runs are supplementary per the project's own docs; all suites still ran |
| Python | 3.12.16 (`.python-version`) | 3.12.2 (backend `.venv`) | Minor drift; no failures attributable |
| Torch | 2.15.0+cpu (Linux constraints) | 2.14.0 (Windows venv) | Linux-only constraint file is not a Windows recipe |
| Node | 22.23.5 (`.nvmrc`) | 22.19.0 | Minor drift; build/test pass |
| npm | 10.9.9 (CI) | 10.8.3 | `npm ci` reproduced lockfile exactly (md5 unchanged) |
| Docker / Compose | — | 29.8.0 / v5.5.1, 8 vCPU, 8 GiB | Adequate; ES+Qdrant+Postgres stacks ran concurrently with Sonar |
| Postgres / ES / Qdrant images | digest-pinned | identical digests present locally | Reproducible |
| Embedding / reranker models | revision-locked (`phase12_e2e/model-lock.json`) | cached snapshots match locked revisions and SHA-256 | Offline model use verified |

`uv` and `psql` are not installed (not required).

## 2. Protected resources — what was deliberately *not* touched

The repository documents protected PostgreSQL instances (5543 phase-12 storage, 5545 recovery DB that the developer `.env` points to, 5544 demo) plus shared `mediflow-elasticsearch`, `mediflow-qdrant`, `mediflow-sonarqube`, and a developer provider quota store holding three unresolved leases. None was mutated: all execution used **newly created, labelled containers on random high loopback ports with generated credentials**, removed afterwards (verified by label query). The developer quota store was read once with the read-only `status` command and confirmed unchanged at the end.

## 3. Installation and build

| Step | Result |
|---|---|
| Backend venv (pre-existing, `pip check`-consistent) | imports `app.main` cleanly; ruff/format clean |
| `npm ci --ignore-scripts` | exit 0 in 235 s; lockfile byte-identical |
| `npm audit --audit-level=low` | **0 vulnerabilities** |
| `next typegen`, `tsc --noEmit`, `eslint .` | all exit 0 |
| `next build` (Next 16.4.6, standalone) | exit 0 in 38 s |
| Docker image builds | **not re-run** in this audit (prior hosted CI evidence exists; see 10 §6) |

## 4. Backend execution

* **Startup:** `uvicorn app.main:app --no-proxy-headers` against the audit stack. Lifespan verifies the DB is at Alembic head (`app/db/startup.py`), creates RAG and LangGraph runtimes. Cold start loads embedding+reranker on first use (first retrieval 23.9 s; first workflow 37.8 s).
* **Health endpoints:** `/api/v1/health` 200, `/api/v1/ready` 200 (`database: ready, usage_controls: ready`), `/api/v1/knowledge/health` 200 with both backends reachable/initialised. `/docs` (OpenAPI UI) and `/api/v1/metrics` are publicly reachable.
* **Migrations:** 19 revisions applied in 4 s; `alembic check` reports no model drift; `downgrade base` + `upgrade head` succeed (full reversibility on an empty DB).
* **Logs:** JSON lines with correlation IDs, but the formatter drops message text (`"event": "application.log"` with no message) and provider failures carry only an error category — see AUD-028.

## 5. Frontend execution

The production standalone build was served with `node server.js` on 127.0.0.1:3765 (`BACKEND_API_URL` → audit backend). Unauthenticated `/dashboard` → 307 to `/login?from=…`; login works; session cookie is httpOnly (not visible to `document.cookie`, nothing in web storage). No console errors on dashboard, encounter or patient pages. Response headers contain only `X-Powered-By: Next.js` (no CSP/XFO/nosniff — AUD-017).

## 6. Infrastructure execution

| Service | How verified | Result |
|---|---|---|
| PostgreSQL 16 | migrations, CRUD, triggers, restart with volume | PASS — data identical after `docker restart`; append-only trigger blocks UPDATE/DELETE, **TRUNCATE allowed** |
| Elasticsearch 8.19.3 (security on) | per-run least-privilege users (query vs ingestion), ingest 43 chunks, lexical queries | PASS — anonymous access rejected; least-privilege roles work |
| Qdrant 1.19.1 (API key + JWT RBAC) | read-only vs read-write JWTs, collection 384-d cosine, 43 points | PASS |
| LangGraph Postgres checkpointer | paused workflow across DB + API restart | PASS — resumed to completion |
| LLM provider (Groq, `openai/gpt-oss-120b`) | 31 attempts under an audit-only quota store (cap 60) | 25 × HTTP 200, 6 × rate-limited (handled poorly — AUD-005) |
| Redis / background workers | not part of the architecture | N/A (quota store is SQLite) |

## 7. Blockers and limitations encountered

1. Three acceptance suites first failed at model download because the harness only accepts evidence paths under `reports/ci` or `audit/stage-2` (my path choice). Re-run with a compliant path: all passed.
2. `pip-audit` is not installed in the backend venv; per the brief (no unnecessary installs) Python advisory scanning was not re-run.
3. Docker images were not rebuilt/rescanned (time and resource budget); prior hosted evidence is cited with its acceptance caveats.
4. A peer Claude session ("Stage 2 evidence closeout") committed the previously uncommitted working-tree changes during the audit (HEAD moved to `616edc4` on `claude/presentation-walkthrough-fixes`, PR #4). Backend code tested is identical to that HEAD; frontend checks were re-run on `616edc4` (pass). The peer was notified not to stage the audit directories.

## 8. Can the application run from a clean environment?

**Yes, with caveats.** Using only repository content plus Docker images and public models, the backend, frontend, PostgreSQL, Elasticsearch and Qdrant were brought up from nothing, migrated, seeded and exercised. Caveats: the documented operator path is spread across `OPERATOR_RUNBOOK.md`, `docs/stage-2/ENVIRONMENT_COMMANDS.md` and phase READMEs; the default `docker-compose.yml` depends on gitignored `secrets/*.env` files and binds services to fixed ports; there is no single "make dev" entrypoint; and live AI requires a provider key plus a freshly initialised quota store.
