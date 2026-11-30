# Repository inventory update — 19 November 2026

The initial inventory below remains a baseline. Current Git inventory counts 765 tracked files and 794 tracked or untracked non-ignored paths before the audit refresh. This count excludes ignored environments, build output, cache, private runtime state, dependencies and evidence. Those exclusions are intentional. A defensible current count of files individually reviewed line by line is unavailable.

| Current Stage 4 paths | Purpose | Status and evidence | Remaining |
|---|---|---|---|
| .github/workflows/ci.yml, scripts/branch-protection.json | Local mandatory gates and required check definition | Local gates verified, hosted execution blocked | Publish reviewed PR and observe exact-head checks |
| backend/Dockerfile, backend/.dockerignore, backend/docker-entrypoint.sh, backend/constraints-*.txt, backend/pyproject.toml | Constrained install, safe image, startup validation | Pinned build and disposable smoke verified | Backend and image advisory scans |
| frontend/Dockerfile, frontend/.dockerignore, frontend/next.config.mjs | Standalone frontend image | Build and proxy smoke verified | Hosted build and broader browser acceptance |
| backend/run_offline_tests.py, backend/offline-tests.json, backend/ci_offline_guard.py | Audited safe test selection | 1,361 + 14 fresh passes | Hosted repeat |
| compose.stage4.yml, docker-compose.yml, scripts/stage4_ops.py | Disposable environment and shared service configuration | Isolated verified; shared rollout blocked | Authenticated shared maintenance and restore |
| backend/app/core/config.py, backend/app/rag/runtime.py and associated Stage 4 tests | Secret/config validation and authenticated retrieval | Startup negatives and isolated search verified | Shared TLS/client and live-provider proof |
| backend/app/api/v1/endpoints/health.py, backend/app/core/observability.py | Health, readiness, process-owned metrics | Isolated failure/recovery verified previously | Aggregation/alert delivery |
| frontend/components/PatientIntakeWorkflow.tsx, frontend/components/workflow/WorkflowActionPanel.tsx | Result handling in workflow UI | Typecheck/Vitest pass | Broader browser acceptance |
| scripts/verify_*.py, OPERATOR_RUNBOOK.md, Stage 4 reports | Operational checks and evidence | Isolated exercises verified | Independent release environment |

[Stage 4 inventory and exact diff scope](STAGE4_EXECUTIVE_SUMMARY.md) and [baseline evidence](STAGE4_BASELINE_REPORT.md) provide path-level detail. Records for earlier changed areas are in the Stage 2 and Stage 3 executive summaries. This update does not claim a new line-by-line review of every current file.

## Historical inventory — 17 November 2026


# File-by-file audit

Audit date: 17 November 2026. This inventory lists current source, test, migration, and documentation files. Generated caches, `node_modules`, `.venv`, and the historical `audit/` evidence tree are excluded.

## How to read the status column

- **Verified Working** means this session executed the behavior or a direct automated test of it.
- **Implemented but Untested** means the implementation is present and consistent with neighboring tests, but this session did not execute that file's runtime path.
- **Partially Implemented** means a required behavior is missing or intentionally stubbed.
- **Broken** means executing the file as designed would damage or misrepresent a live dependency.

A module-level status is not a claim that every line was read. Files marked as read this session were opened directly. The others were classified from their package role, imports, tests, and the execution results.

## Entry points confirmed by reading

| File | What it actually does |
|---|---|
| `backend/app/main.py` | Builds FastAPI, CORS, traffic and payload middleware, and a lifespan that opens RAG plus LangGraph checkpoint resources |
| `backend/app/api/v1/router.py` | Mounts health, auth, clinical, billing, workflow, knowledge, and record-extension routers under `/api/v1` |
| `backend/app/orchestration/graph.py` | Compiles the real records, knowledge, and documentation nodes, then the mock workflow-action node |
| `backend/tests/conftest.py` | Points tests at `TEST_DATABASE_URL` and drops that public schema at session end |
| `frontend/proxy.ts` | Redirects cookie-less `/dashboard` requests to `/login`; it does not validate the token |
| `frontend/app/login/page.tsx` | Posts credentials to the local auth proxy and surfaces transport failure |

## Matrix

| File / Component | Purpose | Current Status | Issues | Test Evidence | Required Action | Priority |
|---|---|---|---|---|---|---|
| `backend/app/__init__.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/api/__init__.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/__init__.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/__init__.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/appointments.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/audit_events.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/auth.py` | API route | Implemented but Untested | Read this session. Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/billing.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/clinical_documents.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/clinical_proposals.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/communication_drafts.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/counselling_sessions.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/encounters.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/health.py` | API route | Implemented but Untested | Read this session. Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/intake_records.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/knowledge.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/medication_records.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/patient_files.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/patient_intake.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/patient_tasks.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/patients.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/pre_visit_summaries.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/protected.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/users.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/workflow_actions.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/endpoints/workflows.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/idempotency_helper.py` | API route | Implemented but Untested | Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/api/v1/router.py` | API route | Implemented but Untested | Read this session. Connected HTTP not executed this session | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/__init__.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/config.py` | Config, errors, traffic | Verified Working | Read this session. Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/exceptions.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/identity_normalization.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/logging.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/middleware.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/observability.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/payload_limits.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/traffic.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/traffic_middleware.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/core/validation_errors.py` | Config, errors, traffic | Verified Working | Traffic, JWT, and redaction tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/db/__init__.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/db/base.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/db/session.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/__init__.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/auth.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/db.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/idempotency.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/orchestration.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/rbac.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/dependencies/services.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/evaluation/__init__.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/aggregation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/checks.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/cli.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/configuration.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/__init__.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/__init__.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/base_annotations.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/citation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/combinations.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/contradiction.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/documentation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/fabrication.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/fixtures.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/injection.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/insufficiency.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/isolation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/live_evidence_revision.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/regeneration.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/authoring/retrieval.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/coverage.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/golden.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/loader.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/models.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/datasets/validation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/durability.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/durable_llm.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/errors.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/__init__.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/base.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/citation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/documentation.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/grounding.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/injection.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/ranking.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/regeneration.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/retrieval.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evaluators/safety.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/evidence.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/feedback.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/gates.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/judge.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/latency_probe.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/live_llm.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/metric_contract.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/metrics/__init__.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/metrics/retrieval.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/models.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/paths.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/provenance.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/publication.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/regression.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/reliability.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/report_view.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/reporting.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/routing.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/runner.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/stability.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/taxonomy.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/evaluation/version.py` | Evaluation harness | Implemented but Untested | Offline evaluation tests passed; live acceptance open | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/__init__.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/assertion_lexicon.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/citation_grounding.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/client.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/fact_assertion.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/fake.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/grounding.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/json_parse.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/observability.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/output_contract.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/patient_grounding.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/prompts.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/schemas.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/structured.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/llm/types.py` | LLM grounding and client | Implemented but Untested | Offline grounding tests passed; no new live call | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/main.py` | Source file | Implemented but Untested | Read this session. Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/mcp/__init__.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/client.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/errors.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/gateway.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/handlers.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/identity.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/invocation_audit.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/metrics.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/profiles.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/registry.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/runtime.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/schemas.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/mcp/server.py` | In-process MCP | Implemented but Untested | Not in this session's pytest selection | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/__init__.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/appointment.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/audit_event.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/clinical_document.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/clinical_proposal.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/communication_draft.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/counselling_session.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/document_revision.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/encounter.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/enums.py` | ORM model | Implemented but Untested | Read this session. Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/idempotency_key.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/intake_record.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/invoice.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/medication_record.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/patient.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/patient_file.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/patient_intake_session.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/patient_task.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/payment.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/pre_visit_summary.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/proposal_decision.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/user.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/models/workflow_action_execution.py` | ORM model | Implemented but Untested | Tables present on 5545; row counts mostly zero | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/orchestration/__init__.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/contracts.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/graph.py` | LangGraph workflow | Partially Implemented | Records, knowledge, and documentation are real. Workflow action is MockWorkflowActionService | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/identifiers.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/mocks.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/nodes.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/runtime.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/orchestration/state.py` | LangGraph workflow | Partially Implemented | Action node remains the Phase 3 mock | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/provision_admin.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/rag/__init__.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/chunking.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/cli.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/contracts.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/embeddings.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/evaluation.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/filters.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/fusion.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/hybrid.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/ids.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/infrastructure/__init__.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/infrastructure/elasticsearch_repository.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/infrastructure/qdrant_repository.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/ingestion.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/models.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/parsing.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/query.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/reranker.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/retrievers.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/rag/runtime.py` | Hybrid retrieval | Partially Implemented | Indexes reachable with 43 items; query not executed | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/repositories/__init__.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/appointment_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/audit_event_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/clinical_document_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/clinical_proposal_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/communication_draft_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/counselling_session_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/document_revision_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/encounter_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/idempotency_key_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/intake_record_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/invoice_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/medication_record_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/patient_file_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/patient_intake_session_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/patient_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/patient_task_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/payment_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/pre_visit_summary_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/proposal_decision_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/user_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/repositories/workflow_action_execution_repository.py` | Persistence | Implemented but Untested | Recovery schema matches models; CRUD not executed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/schemas/__init__.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/appointment.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/audit_event.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/auth.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/billing.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/billing_policy.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/clinical_document.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/clinical_proposal.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/common.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/communication_draft.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/counselling_session.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/encounter.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/intake_record.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/knowledge.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/medication_record.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/pagination.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/patient.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/patient_file.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/patient_intake.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/patient_task.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/pre_visit_summary.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/resource_budgets.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/user.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/workflow.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/schemas/workflow_action.py` | Request/response schema | Implemented but Untested | Used by offline validation tests where present | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/security/__init__.py` | Auth primitive | Verified Working | Password and JWT unit tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/security/jwt.py` | Auth primitive | Verified Working | Password and JWT unit tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/security/password.py` | Auth primitive | Verified Working | Password and JWT unit tests passed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/__init__.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/appointment_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/audit_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/auth_service.py` | Domain service | Partially Implemented | Unknown email returns before password verification, so login timing can reveal whether an account exists | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/billing_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/clinical_document_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/clinical_proposal_decision_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/clinical_proposal_generator.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/clinical_proposal_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/communication_draft_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/counselling_session_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/document_fact_extractor.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/document_revision_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/documentation_agent.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/encounter_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/file_storage.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/idempotency_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/intake_questioning.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/intake_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/knowledge_retrieval_agent.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/knowledge_retrieval_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/medication_record_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_access.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_file_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_history_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_intake_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_matching_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/patient_task_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/pre_visit_analysis.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/pre_visit_summary_generator.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/pre_visit_summary_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/proposal_validation.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/records_retrieval_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/reference_validation.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/regeneration_policy.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/user_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/workflow_action_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/services/workflow_orchestration_service.py` | Domain service | Implemented but Untested | Offline tests cover many services; no live DB run | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/app/usage_controls.py` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/app/workflow_actions/__init__.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/approval.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/context.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/dispatcher.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/handlers.py` | Deterministic actions | Implemented but Untested | Read this session. API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/identity.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/app/workflow_actions/transitions.py` | Deterministic actions | Implemented but Untested | API exists; graph path and UI do not execute it | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/tests/__init__.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/committed_cleanup.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/conftest.py` | Automated test | Broken | Session fixture creates and drops schema on the live 5543 test URL | See TEST_EXECUTION_REPORT.md | Do not run against 5543; use the guarded runner | P1 |
| `backend/tests/helpers.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/mcp_support.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/rag_fakes.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/raw_factories.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_compact_measurement_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_documentation_trust_boundary.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_instruction_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_instruction_workflow.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_knowledge_patient_boundary.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_knowledge_patient_remediation.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_multi_value_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_numeric_evidence_domain.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_parenthetical_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_signed_measurement_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/security_adversarial/test_temporal_grounding.py` | Automated test | Verified Working | Selected adversarial modules passed in the offline run | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_appointment_contract.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_appointment_error_classification.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_appointments.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_audit_events.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_audit_rollback.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_auth.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_billing.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_billing_policy.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_citation_grounding.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_documents.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_acceptance.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_adversarial.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_api.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_contract.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_decision.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_generation.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_clinical_proposal_persistence.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_counselling_sessions.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_db.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_document_revisions.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_documentation_agent.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_e2e_system_verification.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_encounters.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_aggregation.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_citations.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_configuration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_current_baseline.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_dataset_expansion.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_dimensions.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_durability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_durable_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_label_routing.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_live_llm.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_regression.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_regression_integrity.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_reliability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_replay.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_reporting.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_retrieval.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_safety_gate.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_stability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_timeout_scope.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_unit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_evaluation_version.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_fact_assertion.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_health.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_idempotency.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_identity_normalization.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_intake_questioning.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_intake_records.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_jwt_configuration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_jwt_validation.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_knowledge_agent_rag_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_knowledge_retrieval_agent.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_latency_probe.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_llm_client.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_llm_live.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_llm_observability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_llm_unavailable.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mcp_audit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mcp_authorization.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mcp_concurrency.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mcp_contracts.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mcp_langgraph.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_medication_records.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mf06_evidence_candidate.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mf06_output_contract.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mf06_remediation.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_mf25_transport_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_operational_observability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_orchestration_concurrency.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_orchestration_durability.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_orchestration_unit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_orchestration_workflow.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_password_policy.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_audit_minimization.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_files.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_history.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_intake.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_intake_concurrency.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_intake_persistence.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_intake_security.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_intake_state_machine.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patient_matching.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_patients.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_pre_visit_summary.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_provider_credential_boundary.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_api.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_corpus.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_golden.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_hybrid.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rag_unit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_rbac.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_records_retrieval_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_records_retrieval_unit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_regeneration_policy.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_resource_budgets.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_startup_cleanup.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_telemetry_exception_chains.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_traffic_controls.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_traffic_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_user_directory.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_validation_redaction.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_action_authorization.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_action_concurrency.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_action_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_action_unit.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_correlation.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_integration.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_phase6.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_phase7.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/tests/test_workflow_transaction_faults.py` | Automated test | Verified Working | Included only if the offline run selected it | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `backend/phase12_e2e/__init__.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/acceptance_setup.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/acceptance_storage.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/connected_support.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/diagnose_storage.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/fixtures.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/freeze_snapshot.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/inspect_recovery_candidate.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/inventory_backup_volumes.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/observability_probe.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/README.md` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/rebuild_synthetic.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/regression_fixtures.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/restore_frozen_snapshot.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/run.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/security_support.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/storage.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/summarize_acceptance.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_acceptance_guards.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_connected.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_lifecycle.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_p0_unit.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_security_ai.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_security_api.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/test_security_surface.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/verify_clean_activation.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/phase12_e2e/verify_recovery_candidate.py` | Guarded acceptance | Partially Implemented | Guard tests passed; connected suites not run | See TEST_EXECUTION_REPORT.md | Retain | P1 |
| `backend/alembic/versions/05f428eb011a_create_encounters_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/27a2751926f7_create_audit_events_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/3e8b5c1d9a47_create_patient_files_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/5a1f8c3b7d29_create_counselling_sessions_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/7c2d9e4a1b68_create_billing_tables.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/80ae1f3c3521_create_intake_records_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/832786e756df_create_appointments_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/9d4f2a71c0b3_create_medication_records_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/b3037e7178dc_create_idempotency_keys_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/b7c9e2d4a11a_patient_intake_sessions.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/c216a8f0e74d_create_clinical_documents_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/c8d0f3e5b21b_patient_intake_session_version.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/d892ee483d67_create_users_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/d9e1f4b6c31c_create_pre_visit_summaries.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/e1a2b3c4d51c_create_clinical_proposal_tables.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/e4f7a91c2b08_create_document_revisions_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/ede1e2f1315a_create_patients_table.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/f2a3b4c5d62c_proposal_decision_reason_only_for_rejection.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `backend/alembic/versions/f3b7c1a84e20_create_workflow_action_tables.py` | Migration | Implemented but Untested | 5545 alembic head is 5a1f8c3b7d29; not reapplied | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/appointments/[appointmentId]/status/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/appointments/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/auth/login/route.ts` | Page or route handler | Implemented but Untested | Read this session. Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/auth/logout/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-documents/[documentId]/finalize/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-documents/[documentId]/reject/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-documents/[documentId]/reopen/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-documents/[documentId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-documents/[documentId]/submit/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-proposals/[proposalId]/decision/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-proposals/[proposalId]/decisions/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-proposals/[proposalId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/clinical-proposals/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/counselling-sessions/[sessionId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/counselling-sessions/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/encounters/[encounterId]/clinical-documents/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/encounters/[encounterId]/intake-records/[intakeId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/encounters/[encounterId]/intake-records/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/encounters/[encounterId]/status/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/encounters/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/invoices/[invoiceId]/issue/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/invoices/[invoiceId]/payments/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/invoices/[invoiceId]/void/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/invoices/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/medication-records/[recordId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/medication-records/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-files/[fileId]/content/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-files/[fileId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/abandon/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/answers/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/complete/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/decline/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/demographics/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/history/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/next-question/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/[sessionId]/symptoms/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/identify/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patient-intake/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patients/[patientId]/files/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patients/[patientId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/patients/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/pre-visit-summaries/[summaryId]/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/pre-visit-summaries/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/protected/admin/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/protected/doctor/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/workflows/[workflowId]/resume/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/api/workflows/route.ts` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/appointments/[appointmentId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/appointments/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/appointments/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/audit/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/documents/[documentId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/documents/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/[encounterId]/documents/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/[encounterId]/intake/[intakeId]/edit/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/[encounterId]/intake/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/[encounterId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/encounters/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/intake/[sessionId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/intake/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/layout.tsx` | Page or route handler | Implemented but Untested | Read this session. Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/page.tsx` | Page or route handler | Implemented but Untested | Read this session. Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/billing/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/billing/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/counselling/[sessionId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/counselling/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/counselling/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/edit/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/files/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/medications/[recordId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/medications/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/medications/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/[patientId]/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/new/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/dashboard/patients/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/error.tsx` | Page or route handler | Implemented but Untested | Read this session. Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/layout.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/login/page.tsx` | Page or route handler | Implemented but Untested | Read this session. Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/app/page.tsx` | Page or route handler | Implemented but Untested | Build passed; only login and dashboard redirect browsed | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/components/AppointmentForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/AppointmentStatusActions.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ClinicalDocumentWorkspace.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/CounsellingSessionForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/EncounterForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/EncounterStatusActions.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ErrorBanner.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/IntakeForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/IntakeStartForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/InvoiceCreateForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/InvoiceStatusActions.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/layout/LogoutButton.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/layout/nav.ts` | UI component | Partially Implemented | Read this session. Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/layout/PageHeader.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/layout/Sidebar.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/layout/TopBar.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/MedicationRecordForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/NewClinicalDocumentForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PaginationControls.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/patient/PatientContextHeader.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientFileDeleteButton.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientFileUploadForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientHistoryPanel.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientIdentityPanel.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientIntakeWorkflow.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/PatientSectionNav.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/pre-visit/ClinicalContext.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/pre-visit/PreVisitCopilot.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/pre-visit/SummaryNarrative.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ProgressiveQuestion.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/proposals/ClinicalProposals.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/proposals/DecisionDialog.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/proposals/DecisionHistory.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/proposals/ProposalCard.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/proposals/ProposalDecisionControls.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/RecordPaymentForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/StatusBadge.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/SymptomIntakeForm.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ui/Button.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ui/DataTable.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ui/EmptyState.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/ui/StatusBadge.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/workflow/WorkflowReviewActions.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/workflow/WorkflowSection.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/components/workflow/WorkflowStartButton.tsx` | UI component | Partially Implemented | Two StatusBadge modules are both imported | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/eslint.config.mjs` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/lib/api-proxy.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/api.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/backend.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/client-transport.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/constants.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/cx.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/format.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/idempotency-key.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/idempotent-submission.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/intake-steps.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/money.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/patient-names.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/pre-visit.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/proposals.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/protected-proxy.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/request-transport.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/session.ts` | Frontend client logic | Verified Working | Read this session. Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/transport-errors.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/types.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/use-json-mutation.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/lib/use-upload-mutation.ts` | Frontend client logic | Verified Working | Vitest covered transport, billing, and proposals | See TEST_EXECUTION_REPORT.md | Retain | P2 |
| `frontend/next-env.d.ts` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/next.config.mjs` | Source file | Implemented but Untested | Read this session. Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/proxy.ts` | Source file | Implemented but Untested | Read this session. Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/clinical-proposals.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/counselling-session-form.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/direct-fetch-idempotency.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/format.test.ts` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/idempotent-submission.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/invoice-create-form.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/login-transport.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/medication-record-form.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/pre-visit-copilot.test.tsx` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/quota-proxy.test.ts` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/transport-consumers.test.ts` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/transport-postgres.integration.test.ts` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/tests/transport.test.ts` | Frontend test | Verified Working | 209 passed, 1 skipped | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `frontend/vitest.config.ts` | Source file | Implemented but Untested | Classified by module, not line-reviewed | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/billing-correctness-mf09-mf12.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/dependency-security-remediation.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/evaluation-metrics.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/guarded-integration-acceptance.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/implementation-progress.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf03-baseline-review.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf04-workflow-recovery.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf05-local-activation.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf05-usage-controls.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-benchmark-remediation.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-candidate-evidence-review.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-groq-benchmark.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-live-model-acceptance.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-retained-slot-pilot-proposal.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-retained-slot-pilot-results.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf06-review-record-template.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf25-transport-outages.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf45-backup-recovery-verification.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/mf45-storage-recovery-plan.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/observability-completion.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/phase-11a-patient-intake.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/phase-11c-clinical-proposals.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/phase-12-closeout.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/phase-12-instruction-grounding.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/phase-12-patient-record-extensions.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |
| `docs/project-audit-2026-10-21.md` | Documentation | Partially Implemented | Closeout is current; README phase history is stale | See TEST_EXECUTION_REPORT.md | Retain | P3 |

Rows: 658
