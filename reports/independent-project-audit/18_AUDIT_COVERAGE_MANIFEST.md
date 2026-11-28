# 18 — Audit Coverage Manifest

Per-file manifest (every tracked file with category, size, line count and review depth): [`machine-readable/audit_coverage_manifest.csv`](machine-readable/audit_coverage_manifest.csv); category totals: [`machine-readable/audit_coverage_summary.json`](machine-readable/audit_coverage_summary.json).

## 1. Review depth by area

| Area | Files | Depth | Who | Executed? |
|---|---|---|---|---|
| Backend API, services, repositories, models, schemas, core, security, dependencies, workflow_actions, alembic, Dockerfile, entrypoint | 186 | Line-by-line static review | Backend sub-reviewer (`working-notes/backend_core_static_review.md`) + auditor spot checks (main.py, config.py, traffic.py, health.py, idempotency_service.py, auth.py, audit_events.py, knowledge.py) | Yes — tests + live API |
| AI: `app/llm`, `app/rag`, `app/orchestration`, `app/mcp`, AI services | ~70 | Line-by-line | AI sub-reviewer (`working-notes/ai_rag_static_review.md`) + auditor (client.py, structured.py diff, grounding.py splitter, graph.py) | Yes — live LLM/RAG |
| AI evaluation package `app/evaluation` | 60 | Structure skim; gates, metrics, runner, live_llm, checks read closely | AI sub-reviewer | Offline tests only |
| Knowledge corpus + golden set | 21 | Read; chunk ids recomputed | AI sub-reviewer + auditor | Ingested + evaluated |
| Evaluation datasets (`backend/data/evaluation`) | 16 | Summarised (125k lines JSON) | AI sub-reviewer | No |
| Frontend app, components, lib, proxy, configs, Dockerfile, tests | 131 | Line-by-line | Frontend sub-reviewer (`working-notes/frontend_static_review.md`) + auditor (next.config, proxy.ts) | Yes — build/tests/browser |
| Backend tests | 153 | Executed in full; assertion quality sampled (conftest, traffic test, instruction test, helpers) | Auditor | Yes (all) |
| Acceptance harness `phase12_e2e` | 50 | Provisioning code read (ephemeral_environment, ephemeral_rag, ephemeral_storage, fixtures excerpt, prepare_models, prepare_rag) | Auditor | Yes (4 suites) |
| CI/CD `.github` | 6 | Read (ci.yml, release-checks.yml, backend-setup action, CODEOWNERS, branch protection) | Auditor | Not run on GitHub (hosted runs cited) |
| DevOps scripts | 28 | Inventoried; CI-referenced scripts skimmed; `scripts/test_*.py` executed | Auditor | Unit tests yes |
| Documentation | 133 | Key documents read (README, RELEASE_SCOPE, PRGD extract, ENVIRONMENT_COMMANDS, STAGE_2_FINAL_VERIFICATION, mf05 usage controls); others inventoried | Auditor | — |
| Prior reports/evidence (`reports/**`, root `*_REPORT.md`) | 192 | Inventoried; claims sampled and treated as hypotheses | Auditor | — |
| Untracked `docs/project-report/**` (388) and `.presentation-review/` | 397 | Inventoried only | — | — |

## 2. Exclusions (with reason)

* `node_modules/`, `.venv/`, `.next/`, `__pycache__/`, `.mypy_cache/`, `.ruff_cache/` — generated.
* `secrets/`, `backend/.env*`, `frontend/.env.local` — **values never read or printed**; only variable names inspected.
* Binary artefacts (`*.pdf`, `*.docx`, `*.zip`, images) — inventoried, not parsed (PRGD content taken from the repository's own extraction).
* Developer databases/volumes and the shared Elasticsearch/Qdrant/SonarQube containers — deliberately not accessed.
* `backend/data/patient_files/` — local development uploads; not opened.

## 3. Coverage statement

All first-party application source (backend `app/`, `alembic/`, frontend `app/`, `components/`, `lib/`, configs) received line-level static review by a dedicated reviewer and was exercised at runtime. Evaluation datasets, prior-agent reports and generated project-report material were inventoried and sampled, **not** reviewed line-by-line; this report therefore does **not** claim complete line-level coverage of documentation or evidence files.

## 4. Consistency cross-check performed before completion

* Every issue in `15_COMPLETE_ISSUE_REGISTER.md` cites evidence files that exist in `evidence/` or `working-notes/`.
* Every FR row in `08` links to issues present in `15`; every roadmap task in `16` references issues in `15` (31 tasks covering 51 issues).
* Scorecard (14) category inputs match the FR/NFR statuses in 08 and test totals in 11.
* Test totals in 00/11/COMPLETE agree (3,265 executions; 3,257 pass; 2 fail; 6 skip).
