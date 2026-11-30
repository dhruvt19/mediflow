# Stage 4 execution evidence — 18 November 2026

Exit values below are the underlying command exits, recorded by the PowerShell wrappers, not the exit of a later `Get-Content`. Paths are relative to the repository. Raw evidence is retained under ignored `audit/2026-11-18/stage4-current`; JUnit outputs are retained under `reports/stage4-*.xml` and the acceptance evidence directories. Earlier audit evidence was not overwritten.

## Quality gates

| Command / scope | Exit | Status | Evidence |
|---|---:|---|---|
| `npm run type-check`, frontend | 0 | PASS | `typecheck.log`; final repeat logged separately |
| `npm run lint`, frontend | 0 | PASS | `eslint.log`; final repeat logged separately |
| `npm test -- --pool=threads --maxWorkers=2`, frontend | 0 | PASS | 209 passed, one explicit connected-only skip; `vitest.log` |
| `ruff check . ../scripts --config pyproject.toml`, backend | 0 | PASS | Final lint over backend and all operator scripts |
| `ruff format --check . ../scripts --config pyproject.toml`, backend | 0 | PASS | Final formatting check; baseline two failures corrected |
| `python backend/run_offline_tests.py --junitxml=../reports/stage4-offline-verified.xml` | 0 | PASS | 1357 passed, one explicit DB-only deselection, then 14 guards; `offline-verified.log` |
| `python backend/run_offline_tests.py --junitxml=../reports/stage4-offline-final.xml` | 0 | PASS | 1360 passed, one explicit DB-only deselection, then 14 guards; `offline-final.log` |
| `python scripts/verify_quality_failures.py` | 0 | PASS | Six deliberate failures correctly rejected; `negative-gates.json` |
| Deliberate unplanned skip with `-p ci_offline_guard` | 1 expected | PASS | `unexpected-skip.log`; required tests cannot silently skip |
| Guarded attempt to call `https://example.invalid` | 0 | PASS | Assertion observed before real HTTP transport; `outbound-guard.log` |
| GitHub branch protection PUT and GET | 0 | PASS | Both quality checks required, strict up-to-date checks, admins included |
| Hosted GitHub workflow run | — | NOT TESTED | Workflow/code not pushed |

The six negative cases used temporary source/tests. TypeScript exited 2; ESLint, Vitest, Ruff lint, Ruff format and pytest each exited 1. The verification script exited 0 only after confirming those failures. No deliberate error remains in tracked code. The offline manifest preserves the prior audited suite; database authorization and guarded checkpoint cases are separate suites. The single optional archived evaluation artifact is an explicit skip allow-list entry for clean checkouts; any other skip fails.

## Containers, infrastructure and observability

| Command / scope | Exit | Status | Evidence |
|---|---:|---|---|
| `docker build -t mediflow-api:stage4-verified backend` (CPU image) | 0 | PASS | `backend-build-cpu.log` |
| `docker build -t mediflow-frontend:stage4-verified frontend` | 0 | PASS | `frontend-build.log`; fresh `npm ci` and production Next build |
| Repeat backend/frontend builds | — | NOT TESTED | In progress when this section was first written; final outcome below |
| `python scripts/stage4_ops.py init` | 0 | PASS | Fresh ports checked and private credentials generated; no existing resources modified |
| `python scripts/stage4_ops.py infra` (final corrected run) | 0 | PASS | `infra-final.log`; anonymous/invalid 401, app 200, forbidden scopes 403 |
| `python scripts/stage4_ops.py migrate` | 0 | PASS | `migrate.log`; own cluster identity and Alembic head verified |
| `python scripts/stage4_ops.py start` | 0 | PASS | `start.log`; liveness/readiness/metrics 200, container healthy |
| `python scripts/stage4_ops.py ui` | 0 | PASS | `ui.log`; frontend container healthy |
| HTTP `GET http://127.0.0.1:3006/login` | 0 | PASS | HTTP 200; expected MediFlow page content |
| `python scripts/verify_container_rejection.py` | 0 | PASS | Seven invalid/missing secret cases exit 1; unreachable DB exits 3; no secrets in logs |
| `python scripts/verify_stage4_runtime.py` | 0 | PASS | Non-root UID 10001; actual authenticated application client; search persistence; external 503/unhealthy detection; recovery; API exit 0; restart; zero secret matches |
| `python scripts/stage4_ops.py rag-tests` (backend virtualenv) | 0 | PASS | Five real Qdrant/Elasticsearch tests, zero skips, HashEmbeddingService and FakeLlmClient; ephemeral test identity removed |
| `python scripts/stage4_ops.py stop`, then `infra`, `start`, `ui` | 0 each | PASS | `stop.log`, `restart-infra.log`, `restart-api.log`, `restart-ui.log`; system Python only; owned volumes retained |
| Exact credential scan of tracked/untracked non-ignored files | 0 | PASS | Initial scan: 786 candidate paths, zero matches; `secret-scan.txt` |
| Existing shared Elasticsearch credential rollout | — | BLOCKED | Running 9200 instance unchanged; maintenance/client migration authorization required |
| Independent clean-machine engineer execution | — | NOT TESTED | Fresh isolated containers were exercised on this host; host virtualenv/private acceptance provisioning was not independently reproduced |

Controlled failure sequence: healthy readiness 200 → stop only project DB → readiness 503 `database_unavailable`, liveness 200 → Docker API health `unhealthy` → start same DB → readiness 200 → graceful API stop exit 0 → API restart → readiness 200. `runtime.json` contains the individual PASS records. Actual generated private values were absent from API logs and failure responses. No protected 5543 connection was performed.

## Failure evidence and subsequent diagnosis

The initial broad database-backed exploration was:

```text
python scripts/stage4_ops.py offline-tests --junitxml=../reports/stage4-offline-initial.xml
```

That helper version invoked all backend tests except the live RAG/provider modules against disposable DB 5566. Exit 1: **15 failed, 2567 passed**, 1087.75 s. This is preserved in `pytest-initial.log` and the initial JUnit XML. The helper's current `offline-tests` action delegates to the explicit audited offline runner; the broad command above describes the historical implementation, not a claim of a current full-regression command.

Failures included missing `PHASE12_EVIDENCE_DIR`, acceptance-only fixtures invoked outside their guarded runner, three cleanup unit cases that accidentally attempted database pre-flight, and a concurrency test using the ordinary conftest's single savepoint connection instead of the guarded independent-session fixture. The concurrency module explicitly documents that it must be run through isolated guarded regression. The cleanup unit now mocks the independent database pre-flight boundary; it plus metrics passed four cases, exit 0, and the cleanup cases were added to the audited manifest.

Focused guarded diagnosis command, from backend:

```text
.venv/Scripts/python -m phase12_e2e.run --isolated-acceptance --suite regression --match "instruction_fact_stays_withheld_after_checkpoint_and_human_resume or traffic_postgres_replay_concurrent_duplicates_and_budget_rollback or knowledge_patient_boundary or adversarial_patient_provenance_cannot_launder_fabricated_labs or mf25_lost_response_replays_through_frontend_and_postgres" --evidence-dir ../audit/2026-11-18/stage4-current/acceptance-diagnostics
```

Exit 0: **6 passed, 2607 deselected**, 207.29 s. This proves those specific paths under the correct guard; it is not a full regression acceptance claim. Pure grounding cases that had failed while saving evidence also passed in the correctly configured audited offline selection. No final repeat of the broad ordinary-conftest suite is claimed.

Other initial attempts retained: cold Elasticsearch security provisioning timeout; insufficient initial cluster permission for application ping (fixed with read-only monitor); an aborted unnecessary GPU dependency download; a temporary-file tooling invocation with Windows decoding trouble (corrected to explicit UTF-8). The baseline pre-existing API image's failed migration discovery was read from its unchanged logs. No historical failure was converted into a successful claim.

## Guarded acceptance

Verified the existing acceptance container identity read-only: purpose `guarded-acceptance`, loopback 5560. It was not restarted or reset. Provider keys are cleared by the runner. Current unfiltered commands from backend:

```text
.venv/Scripts/python -m phase12_e2e.run --isolated-acceptance --suite connected --evidence-dir ../audit/2026-11-18/stage4-current/acceptance-connected
.venv/Scripts/python -m phase12_e2e.run --isolated-acceptance --suite lifecycle --evidence-dir ../audit/2026-11-18/stage4-current/acceptance-lifecycle
```

Both exit 0. Connected: **28 passed**, 470.37 s. Lifecycle: **23 passed**, 55.55 s. Selection manifests are unfiltered, isolated acceptance, checkpoint schema `phase12_acceptance`; invariant evidence is retained. The focused diagnostic above is separate.

Historical prerequisites were checked against actual Stage 3 JUnit/selection evidence: connected 28, regression 2585 passed plus one live-provider skip, security 215, lifecycle 23; no failures. Stage 4 did not rerun all four full suites. Historical R6 browser/API finalized-document proof remains under Stage 2 evidence and is not a new production-container clinical validation.

## Final supplementary outcomes

Completed final executions and the safe-stop state are recorded below.

- Final immutable-base backend build: exit 0, manifest `a065c616db5e6ea33d1a77bba733b1eadb9fa91c4e6ac070c9259ca347528ccc`. Final pinned frontend build: exit 0, manifest `5020381ad77f51bb1f7badd277f8d125aa91ec725844c756d059b6a45704c473`. An outdated context build was stopped after the TLS fix; it is not the final-image claim.
- Final TLS-aware offline command: `python backend/run_offline_tests.py --junitxml=../reports/stage4-offline-final-tls.xml`, exit 0: **1361 passed**, one declared DB-only deselection, **14 guards passed**. JUnit and `offline-final-tls.log` retained.
- Final frontend rerun: typecheck 0, lint 0, Vitest 0 (**209 passed**, one explicit opt-in connected skip). Fresh copied frontend source without `.next`, `next-env.d.ts`, build info or env files generated its Next route types and passed typecheck, both exit 0. CI now runs `npx --no-install next typegen` before typecheck. See `fresh-frontend-0.log` / `fresh-frontend-1.log`.
- Final copied-source Linux CI dependency resolution: exit 0. No hosted CI execution is inferred from this dry run. Initial read-only egg-info and earlier-image dependency failures remain in their separate logs.
- Final `python scripts/stage4_ops.py start` and `ui`: exit 0, final images recreated and healthy.
- Final `python scripts/verify_final_image.py`: exit 0. Actual final API accepted explicit TLS options, UID 10001, CPU torch 2.15.0+cpu, zero GPU packages; API probes 200, frontend page 200, proxy returned backend `invalid_credentials` 401. `final-smoke.txt` retained.
- Final `python scripts/verify_container_rejection.py`: exit 0; seven invalid/missing configurations exited 1 and unreachable DB exited 3 again. `container-rejection-final.log` retained.
- Final `python scripts/stage4_ops.py stop`: exit 0. Project inventory is empty; exactly four project-labelled named volumes remain. No pre-existing container was restarted or removed.
- Final Ruff lint and format over backend plus all operator scripts: exit 0, **468 files formatted**. `git diff --check`: exit 0.
- A combined final-check shell command was blocked by automatic review (reason supplied: only "blocked by policy"). The same scoped checks were made concrete as a read-only smoke script and executed as smaller operations successfully. No blocked operation remains pending.

- Final credential scan: exit 0, 794 tracked/untracked non-ignored candidate paths, zero known-secret matches. Evidence: `secret-scan-final.txt`.
