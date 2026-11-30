# Stage 4 engineering closeout — 18 November 2026

Stage 4 is not fully closed. The source/configuration and operator tooling are implemented, the disposable stack has been exercised, and master branch protection is active. Publishing the workflow for an actual hosted PR run and migrating the pre-existing shared Elasticsearch service remain separate closure requirements. Final pinned builds, startup, secret rejections and shutdown all passed. The dedicated disposable project is stopped; its four named volumes and private secrets are retained.

## Dashboard

| Task | Priority | Initial status | Final status | Verification | Remaining work |
|---|---|---|---|---|---|
| R16 | P1 | Pending / partial dirty draft | BLOCKED | Local type/lint/Vitest/Ruff/offline tests and six negative gates pass; real branch protection applied | Publish reviewed workflow/code and observe hosted PR checks |
| R17 | P2 | Pending / existing failed image | PASS | Repeated pinned images; scratch startup; eight negative cases; TLS accepted; UID 10001; CPU-only runtime; graceful recovery | No local acceptance blocker; remote deployment not performed |
| R18 | P2 | Pending / anonymous shared service | BLOCKED | Dedicated stack: anonymous/invalid 401, app 200, forbidden scopes 403, five authenticated RAG tests, restart persistence | Authorized shared-service maintenance, snapshot/client migration and TLS boundary |
| R19 | P2 | Pending / process-local counters | PASS | JSON scope documented; readiness 200→503→200, Docker unhealthy, graceful restart and safe logs executed | Central aggregation/remote alert delivery are outside this local design |
| R20 | P3 | Pending / scattered historical commands | PASS (isolated-stack proof) | Verified runbook, new labelled resources, system-Python operations, stop/recreate/recovery | Independent physical-host/engineer setup remains explicitly NOT TESTED |

## A. Completed engineering work

Implemented SHA-pinned GitHub Actions quality gates, dependency constraints and an explicit audited offline test runner. The runner blocks external real HTTP transports and unexpected skips, never loads destructive DB fixtures, clears provider keys and disables model downloads. Six deliberate quality failures were rejected without breaking tracked source. Applied GitHub required checks for both jobs, with strict freshness and administrators included.

Created separate non-root backend/frontend images, standalone Next runtime, readiness health checks, private data-volume paths and exec-based graceful shutdown. Fixed container Alembic discovery. Production/staging settings reject missing/known-default/placeholder/weak JWT, database and traffic credentials, suppress secret-bearing error inputs, and preserve explicit database TLS options while disallowing libpq target/credential query overrides.

Secured a new isolated Elasticsearch deployment with generated credentials, a scoped app role and a separate ephemeral test identity. Updated application and integration-test clients to authenticate. Proved anonymous rejection, scoped authorization, actual RAG operation and persistence after restart. Existing shared services and protected data were retained.

Documented process-local metrics and added a JSON snapshot. Proved external readiness failure detection, Docker unhealthy status, database recovery, graceful API exit 0 and restart. Wrote and executed the operator sequence with isolated project resources; added a prominent README link and database warning.

## B. Files modified / created

Paths below are exact repository paths. Baseline partial changes are distinguished in `STAGE4_BASELINE_REPORT.md`; the initial dirty tree was preserved. No commit or push was made.

- `.github/workflows/ci.yml`: mandatory quality jobs, immutable action references, caches, offline execution and visible failures.
- `scripts/branch-protection.json`: exact policy applied to GitHub master.
- `backend/constraints-runtime-py312-linux.txt`, `backend/constraints-ci.txt`, `backend/pyproject.toml`: runtime/dev/build dependency version constraints.
- `backend/offline-tests.json`, `backend/run_offline_tests.py`, `backend/ci_offline_guard.py`: audited selection, safe environment, skip and outbound guards.
- `backend/Dockerfile`, `backend/.dockerignore`, `backend/docker-entrypoint.sh`: non-root image, safe context, startup validation, operator entrypoint and readiness.
- `frontend/Dockerfile`, `frontend/.dockerignore`, `frontend/next.config.mjs`: standalone image, safe context and runtime assets.
- `compose.stage4.yml`: independent labelled disposable PostgreSQL/search/vector/API/frontend stack, retained volumes and loopback ports.
- `docker-compose.yml`, `.env.example`, `backend/.env.example`, `.gitignore`: injectable credentials, loopback source bindings, safe examples and private evidence/secret exclusions.
- `backend/app/core/config.py`: production secret validation and Elasticsearch settings.
- `backend/app/rag/runtime.py`: authenticated Elasticsearch client.
- `backend/app/api/v1/endpoints/health.py`, `backend/app/core/observability.py`: process metrics snapshot and ownership documentation.
- `backend/tests/test_stage4_configuration.py`, `backend/tests/test_stage4_observability.py`: new negative settings/TLS and metrics privacy-contract coverage.
- `backend/tests/test_jwt_configuration.py`, `backend/tests/test_traffic_controls.py`, `backend/tests/test_health.py`: retained/extended draft coverage for production settings and metrics.
- `backend/tests/test_rag_integration.py`, `backend/tests/test_knowledge_agent_rag_integration.py`: authenticated integration helpers.
- `backend/tests/test_startup_cleanup.py`: isolate resource-cleanup tests from database pre-flight.
- `backend/app/services/patient_intake_service.py`, `backend/phase12_e2e/regression_fixtures.py`: formatting-only fixes needed by the mandatory format gate.
- `frontend/components/PatientIntakeWorkflow.tsx`, `frontend/components/workflow/WorkflowActionPanel.tsx`: preserved pre-existing result-narrowing fixes, verified by typecheck/tests/build.
- `scripts/stage4_ops.py`: ownership/cluster-identity guards, secret provisioning, scoped search identities, stack operations and test commands.
- `scripts/verify_quality_failures.py`, `scripts/verify_container_rejection.py`, `scripts/verify_stage4_runtime.py`, `scripts/verify_final_image.py`: negative gates, entrypoint rejections and external failure/recovery verification.
- `README.md`: verified-runbook entry point and protected port warning.
- Nine required reports: `STAGE4_BASELINE_REPORT.md`, `R16_CI_QUALITY_GATE_REPORT.md`, `R17_CONTAINER_AND_SECRET_VALIDATION_REPORT.md`, `R18_ELASTICSEARCH_SECURITY_REPORT.md`, `R19_OBSERVABILITY_READINESS_REPORT.md`, `OPERATOR_RUNBOOK.md`, `STAGE4_TEST_EXECUTION_REPORT.md`, `STAGE4_REMEDIATION_TRACKER.md`, `STAGE4_EXECUTIVE_SUMMARY.md`.

Raw JUnit/log evidence is retained in ignored audit/report locations. Private env/identity files remain under ignored `secrets/`. Historical reports and failure evidence are unchanged.

## C. Tests executed

The full command/exit ledger is `STAGE4_TEST_EXECUTION_REPORT.md`. Typecheck, ESLint, Vitest and Ruff passed; Vitest has 209 passing tests and one declared connected-only skip, whose connected path was separately exercised. Final audited offline selection after the TLS regression addition: **1361 passed**, one declared DB-only deselection, plus **14 guard tests**. Actual connected/lifecycle suites: **28 + 23 passed**. Authenticated Qdrant/Elasticsearch: **5 passed**, no skips. Six focused guarded regressions passed; that is not a full regression claim. Eight real-image invalid/unreachable configuration cases rejected startup as expected.

The exploratory broad ordinary-conftest run initially had **15 failed, 2567 passed**. Its raw evidence is retained. Missing evidence/guarded-runner configuration and the savepoint concurrency harness explain those failures; the relevant guarded cases, corrected cleanup units and configured offline cases subsequently passed. A full broad rerun is NOT TESTED. The explicitly offline-deselected authorization case passed in that broad scratch run.

Linux dependency resolution was checked on a copied clean source tree inside the rebuilt CPU image. The final dry run passed and selected the pinned CI dependency set. Initial read-only source metadata generation and an earlier image dependency resolution failed; those logs remain preserved. An initial pinned frontend metadata fetch failed on a registry network timeout; its successful retry is recorded separately.

## D. Security findings

No production/shared data migration, protected PostgreSQL operation or paid provider call was made. Exact known local/generated credential scans found no matches in candidate source/report files; generated private values were absent from application logs and failure responses. Negative tests use synthetic data only.

The older shared Elasticsearch endpoint at 9200 still returned anonymous HTTP 200 in a read-only probe. Existing Qdrant, SonarQube and other historical all-interface bindings were not changed. Source Compose restrictions apply only after an authorized rollout. Plain HTTP in the new disposable local boundary is not sufficient for shared-network operation; TLS and managed credentials are required there. Docker administrators can inspect environment secrets. No centralized secret manager, production backup restoration, alert pager or live AI clinical acceptance was deployed or claimed.

## E–H. Enforcement and operational status

GitHub master merge policy is actually enforced for `frontend quality` and `backend quality`, strict freshness and admins included. A hosted run of this unpushed workflow is NOT TESTED. Local checks are not represented as hosted status results.

Both application images built and the API started against the new scratch DB. Seven invalid secret/configuration cases exit 1; unreachable DB exits 3. Runtime is non-root. Final immutable-base images were started and passed HTTP/API-proxy, TLS-option, CPU-only and non-root checks, then all eight entrypoint rejection cases passed again. The project was stopped safely, preserving all four named volumes.

Readiness failures are externally visible through HTTP and Docker health; recovery is executed, not inferred from logs. Metrics remain explicitly process-local. The isolated operator sequence was executed and the project safely stopped/recreated with its original volumes and secrets. That is the requested isolated-environment alternative; a second engineer/new physical host was not tested. The no-provider production container did not generate a clinical document.

## I. Verified completion score

Final verified ratios are **R16 5/6**, **R17 7/7**, **R18 4/7**, **R19 5/5**, **R20 5/5**. Shared Elasticsearch security, anonymous rejection and actual running exposure remain separate unverified criteria; successful disposable preparation does not close them.

**Stage 4 completion = 25 * (5/6) + 25 * (7/7) + 20 * (4/7) + 15 * (5/5) + 15 * (5/5) = 87.26%.**

**Stage 4 remaining = 12.74%.** Totals are calculated with unrounded fractions, then rounded. Per-criterion evidence is in `STAGE4_REMEDIATION_TRACKER.md`.

Source/configuration implementation is present for all five tasks. Operational and production readiness remain incomplete despite passing disposable-stack checks. This score measures Stage 4 acceptance, not overall healthcare-product or clinical readiness.

## J. Closure requirements

1. Publish the reviewed changes and record both required GitHub PR checks on the published head.
2. Obtain the shared-service maintenance authorization, verify backup/rollback readiness, migrate existing clients/credentials and prove anonymous rejection plus index preservation on the existing Elasticsearch deployment.

No protected/shared service restart or credential rotation is hidden in these results. Exact commands, remaining limitations and safe recovery boundaries are in the operator runbook.
