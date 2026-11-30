# Stage 2 Baseline Report

**Date:** 2026-11-17 · **Branch:** `master` @ `33e0de1` (+ uncommitted Stage 2 changes)

## 1. Architecture (relevant to R5–R10)

| Layer | Stack | Notes |
|---|---|---|
| API | FastAPI, uvicorn | Lifespan owns `GraphRuntime`, `RagRuntime`, MCP |
| DB | PostgreSQL via SQLAlchemy 2 + Alembic | App schema via Alembic; LangGraph checkpoint tables via `PostgresSaver.setup()` at startup |
| Auth | JWT (doctor register / admin provision) | |
| RAG | Qdrant + Elasticsearch, hybrid retrieve | Indexes: 43 synthetic chunks in `mediflow_demo_knowledge` / `mediflow_knowledge` |
| LLM | OpenAI-compatible HTTP; Fake in `APP_ENV=test` | Live key present in `.env` but Stage 2 API process blanks it |
| Frontend | Next.js 16.4.6 on :3000 | `BACKEND_API_URL=http://127.0.0.1:8000` |

Protected evidence DB: `mediflow-phase12-test-pg` on **5543** — never used for Stage 2 writes. Active Stage 2 disposable DB: **5561** (`mediflow-stage2-e2e-20261117`).

## 2. Prerequisites (before Stage 2 work)

| Item | Status |
|---|---|
| Stage 1 score / push | 95.5%; `master` pushed through `33e0de1` |
| R1 5543 guard | Wired into pytest, Alembic online, `GraphRuntime.create` |
| Next.js | 16.4.6 |
| Qdrant / Elasticsearch | Up; 43 points / 43 docs |
| Live LLM spend approval | **Not granted** — E2E uses Fake LLM (`APP_ENV=test`) with disclosure |
| Commit/push Stage 2 | **Not authorized** — ask before commit |

## 3. Fixtures and evidence already on disk

| Artifact | Role |
|---|---|
| `backend/tests/fixtures/mf06_pilot_doc_conflict_deferred.json` | Captured pilot raw model JSON for R9 |
| `backend/data/knowledge/golden/dataset.json` | 15-query golden set for R10 |
| `audit/2026-11-17/stage2/.disposable-db.env` | Disposable DB URL + traffic secret (git-ignored) |
| `audit/2026-11-17/stage2/.stage2-users.env` | Synthetic admin + 2 doctors (git-ignored) |

## 4. Known blockers entering Stage 2

| ID | Blocker | Impact |
|---|---|---|
| B-LLM | No live LLM spend approval | Documentation draft must use Fake LLM or be marked BLOCKED |
| B-WA | Graph mock workflow-action does not call Workflow Action API | R7 |
| B-INT | Interview completion ≠ encounter intake (E-14) | R8 |
| B-R2 | Authenticated browser flows unfinished in Stage 1 | Closed by R5/R6 |

## 5. Mandated order

Baseline → **R9** → **R5** → **R10** → **R6** → **R7** → **R8** → regression → docs.
