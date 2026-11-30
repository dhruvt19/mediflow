# Disposable stack operator runbook

## Stage 1 verified operational update - 19 November 2026

Current local security/admission state and commands are in [Stage 1 handoff](reports/stage-1-security-and-admission/STAGE_1_RELEASE_GATE.md). The configured application DB is the existing loopback recovery service on 5545, not the named legacy postgres-app service on 5434. Protected 5543 remains untouched. Main Compose DB is now Docker-network-only because separate native Windows PostgreSQL owns host 5432; do not stop or repoint that native service as a workaround.

Original Elasticsearch/Qdrant now require authentication, use retained volumes and separate query/ingestion grants for the actual mediflow_demo_knowledge corpus; backend ignored settings were migrated under owner maintenance approval. Server admin keys live only in restricted ignored stage1 server env files. Qdrant application grants expire seven days after issue and require controlled renewal/reload/reverification. Remote/shared deployments require TLS; local synthetic HTTP is not production transport approval.

The stopped disposable profile below is separate. New `init` generates ingestion credentials plus server/scoped Qdrant keys; `infra` operator-preprovisions the vector collection and query identity cannot globally manage collections. Existing five-key stage4 files are deliberately not overwritten: migrate them under their original ownership/identity guards before using the updated profile. Never delete the only credential file or populated volumes to rerun init. Full re-provisioning of that old profile was not run by Stage 1.

Run the original `python -m app.usage_controls status` from backend for the configured store; status/readiness are read-only. `reconcile` additionally requires actual provider proof, evidence file/checksum, expected original store, new private backup and operator identity; see [procedure](docs/stage-1/MAINTENANCE_PLAN.md). Three original uncertain operator leases remain reserved. TTL/maintenance approval is not terminal evidence; current /ready 503 is intentional. One genuine existing application account completed a real synthetic provider request within unchanged limits; normal provider credits increased, only its new successful reservation ended, and no original reservation was released. No original provider quota state was reset.

Stage 1 full local gate is PASS. Native Windows PostgreSQL already rejects non-loopback access via its existing HBA rules, verified without configuration changes. Sonar operator credentials and a seven-day mediflow project-analysis token are in restricted ignored secrets/stage1-sonarqube.env; restore and login/restart checks passed. Renew bounded tokens before expiry. run-sonar-scan.ps1 requires SONAR_TOKEN in its environment, passes its name to Docker without embedding its value in command arguments, and authenticates the quality-gate API. Production and clinical release remain blocked.

Earlier sections describe the historical disposable workflow; where credential/public-binding statements conflict, this update and current Stage 1 artifacts govern.


**PostgreSQL port 5543 is protected. Do not run test migrations, checkpoint initialization, or disposable-stack setup against this service.** Do not use plain `pytest` with the repository's existing `.env.test`: it targets protected storage and the guard will refuse it. Never run an unqualified `docker compose up`, `down -v`, database reset, index reset, or volume prune as part of this runbook.

## Scope and prerequisites

Run from the repository root in PowerShell. Verified local tools: Python 3.12.2, Node 22.19.0, npm 10.8.3, Docker 29.8.0, Compose 5.5.1. Docker Desktop must already be running. The existing `backend/.venv` and `frontend/node_modules` were available for local verification. Creating a fresh host virtualenv with the Linux-specific constraints is not supported; CI uses Linux Python 3.12. The container build is the clean dependency-install path. All stack-operation helpers also ran with system Python, without a virtualenv; only source-quality/test commands need the existing backend virtualenv. A new host virtualenv installation remains unverified.

Set a convenience variable (no credential values):

```powershell
$stage4Python = 'python' # Stack operations use only the Python standard library.
$stage4TestPython = '.\backend\.venv\Scripts\python.exe'
docker version --format '{{.Server.Version}}'
docker compose version --short
git status --short
docker ps -a --format '{{.Names}}|{{.Image}}|{{.Ports}}|{{.Status}}'
```

This project is `mediflow-stage4-verified`. It has no fixed container names and uses its own named volumes. Ports: scratch API DB 5565; disposable test DB 5566; API 8086; Elasticsearch 9266; Qdrant 6366; optional frontend 3006. Every host binding is loopback. Existing services on 5543, 5545, 5560–5564, 6333 and 9200 are outside this project.

## Provision secrets and infrastructure

```powershell
& $stage4Python scripts/stage4_ops.py init
& $stage4Python scripts/stage4_ops.py infra
& $stage4Python scripts/stage4_ops.py search-probe
```

`init` checks that all new ports are free, generates five independent random synthetic secrets into ignored `secrets/stage4-verified.env`, and refuses to overwrite an existing file. POSIX permissions are owner-only; on Windows keep the repository in your private user directory and restrict the file's ACL if other local users have access. Never print the file or resolved Compose configuration. Docker administrators can inspect container environments; this local setup is not a secret vault.

`infra` starts only this project's PostgreSQL, test PostgreSQL, Elasticsearch and Qdrant. It verifies resource ownership labels, records the scratch PostgreSQL cluster identifier in `secrets/stage4-verified.identity`, and refuses an unexpected identity on subsequent checks. Search credentials are provisioned via the security API. The application identity can monitor the cluster and manage only `mediflow_knowledge`; it cannot administer security or unrelated indexes. Search uses plaintext HTTP only inside this disposable local boundary. Shared/remote deployment requires TLS and its own secret provisioning.

## Build, migrate and start

The following build, migration and startup sequence executed successfully against the dedicated project:

```powershell
docker build -t mediflow-api:stage4-verified backend
docker build -t mediflow-frontend:stage4-verified frontend
& $stage4Python scripts/stage4_ops.py migrate
& $stage4Python scripts/stage4_ops.py start
& $stage4Python scripts/stage4_ops.py ui
& $stage4Python scripts/stage4_ops.py probe
```

Before migration, the helper checks the recorded database system identifier inside the labelled `db` container. Its URL is fixed to the project-local `db:5432/mediflow_stage4`, with the generated private password. It never inherits `backend/.env`. Application startup independently requires the exact Alembic head before checkpoint setup. It does not migrate automatically. The test database uses another service and a tmpfs; never point the offline test helper at the application database.

API: `http://127.0.0.1:8086/api/v1/health`, `/ready`, `/metrics`. Frontend: `http://127.0.0.1:3006/login`. No provider key is passed to the application, and model downloads are disabled. Production AI generation will therefore fail closed until deliberately provisioned; the synthetic test path below uses fake providers. Startup readiness covers PostgreSQL and traffic controls, not transformer caches or live knowledge retrieval.

## Quality and synthetic workflows

```powershell
Push-Location frontend
npx --no-install next typegen
npm run type-check
npm run lint
npm test -- --pool=threads --maxWorkers=2
Pop-Location
& $stage4TestPython -m ruff check backend
& $stage4TestPython -m ruff format --check backend
& $stage4TestPython backend/run_offline_tests.py --junitxml=../reports/stage4-offline.xml
& $stage4TestPython scripts/verify_quality_failures.py
```

The CI offline selection is recorded in `backend/offline-tests.json` and preserves the earlier audited database-free suite. It does not load the schema lifecycle conftest and points at an unused port 9; no database is used. It clears provider credentials, forbids nonlocal real HTTP transports and disables model downloads. One explicitly deselected authorization case requires database fixtures and remains covered by the guarded regression runner. The acceptance guards execute separately with their required plugin. Unexpected skips fail CI; only an explicitly named optional historical generated artifact may be absent. The broad database suite explored on 5566 is a different harness and its failures are retained in the execution report. Vitest's single connected-transport test is opt-in (`MF25_CONNECTED`) and is reported separately from its 209 ordinary tests.

Historical verified browser/API workflow: see `R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md` and its retained raw evidence. It used port 5561, synthetic users and FakeLlmClient. Do not reuse its private credentials or imply that it verifies this new production container.

Historical verified guarded acceptance command (from `backend`, for each of connected/regression/security/lifecycle):

```powershell
.\.venv\Scripts\python.exe -m phase12_e2e.run --isolated-acceptance --suite connected --evidence-dir ..\audit\2026-11-18\stage4-current\acceptance-connected
```

The final Stage 3 run executed all four suites without `--match`, on the independently owned acceptance service at 5560, with identity files under the user's `.codex` directory. This command requires that existing guarded identity and configuration; it is not a clean-machine provisioning command. A Stage 4 rerun, if executed, is explicitly identified in the execution report. Do not use the historical summary command to claim a new run: it reads a fixed older directory.

Authenticated RAG integration against the dedicated search/vector services also passed five tests, using HashEmbeddingService and FakeLlmClient:

```powershell
& $stage4TestPython scripts/stage4_ops.py rag-tests
```

This action creates an ephemeral test identity limited to `mediflow_test_*`, then removes the identity/role in `finally`. It never expands the application identity to test indexes. Missing backends or skipped required tests fail the command. No paid provider is called.

## Monitoring and controlled fault verification

```powershell
& $stage4Python scripts/stage4_ops.py probe
& $stage4Python scripts/verify_stage4_runtime.py
```

The runtime verifier operates only this project's containers. It verifies the actual Elasticsearch client, anonymous/invalid credential rejection and index persistence across a restart. It then stops only the disposable DB, observes `/ready` 503 while `/health` stays 200, waits for Docker `unhealthy`, restarts the DB in `finally`, observes recovery, and checks graceful API shutdown/restart. Do not run it during another engineer's work on this disposable project. Results go to ignored `audit/2026-11-18/stage4-current/runtime.json`.

Metrics JSON is process-local and resets at process restart. It is not Prometheus exposition or a cluster total. Use one API worker per container and probe every container individually. A load balancer can hide an unhealthy instance. Docker health status is a local signal, not a deployed pager/alert service. Configure external monitoring to alert on consecutive non-200 readiness responses; rollout of such a remote alert is unverified.

## Troubleshooting and recovery

- Port conflict: inspect the inventory; leave the owner untouched. Do not change these fixed ports to 5543 or reuse the default Compose project.
- `init` refuses an existing file: reuse it for this project; do not regenerate DB or Elasticsearch passwords for populated volumes. Losing this file requires an approved credential recovery procedure, not deletion of the volumes.
- Database identity mismatch: stop. Establish why the cluster changed before any DDL. Never delete the identity file to bypass the check.
- API exits before serving: inspect `database.startup.refused` events. `schema_revision_mismatch` requires the guarded migration command; `database_unreachable` requires checking the project-local DB. Configuration errors identify fields without printing secrets.
- `/ready` 503 with `/health` 200: inspect DB availability, traffic volume permissions and SQLite initialization. Pool reconnect backoff can delay recovery. Do not disable production usage controls to get green readiness.
- Search 401: ensure the original ignored secret file is present and `infra` completed. Search 403: check the exact index name and the app role. Never switch the app to the `elastic` superuser as a workaround.
- Cold Elasticsearch startup may take several minutes on Docker Desktop. First security API requests can time out; rerunning `infra` on the same owned project is safe and idempotent.
- Models unavailable or `llm_not_configured`: expected in this no-paid-provider stack; use the offline synthetic suites.
- Builds: CPU PyTorch downloads and npm installation require network and free disk space. An existing cache is not proof of a fresh dependency resolution.

Inspect logs without publishing them:

```powershell
docker compose --env-file secrets/stage4-verified.env -f compose.stage4.yml -p mediflow-stage4-verified ps
docker compose --env-file secrets/stage4-verified.env -f compose.stage4.yml -p mediflow-stage4-verified logs --tail 80 api
```

Logs are also retained in Docker; sanitized validation evidence lives under `audit/2026-11-18/stage4-current`. Review for credentials or clinical data before sharing.

## Safe shutdown and restart

```powershell
& $stage4Python scripts/stage4_ops.py stop
# Later, retaining the same private secret file and volumes:
& $stage4Python scripts/stage4_ops.py infra
& $stage4Python scripts/stage4_ops.py start
& $stage4Python scripts/stage4_ops.py ui
```

`stop` removes only this project's containers/network, retains all named volumes and allows 30 seconds for shutdown. The test DB tmpfs is disposable and is lost. There is deliberately no purge command. Volume deletion, shared Elasticsearch credential changes, shared service restarts and production deployment require a separately reviewed recovery/rollback procedure.

## Reproducibility limits

Stage 2 adds a separate receipt-bound disposable acceptance path and pinned Linux
amd64 toolchain. Follow [the Stage 2 commands](docs/stage-2/ENVIRONMENT_COMMANDS.md)
for that environment. The frontend production image now runs the same pinned Node
binary in a minimal nonroot image with no shell or package manager; perform changes
through a reviewed rebuild, rather than an interactive runtime package installation.
Historical Stage 4 commands and results below retain their original scope.

Fresh containers and dedicated storage are used for the Stage 4 checks. Historical synthetic E2E and guarded acceptance evidence are prerequisite evidence, not a claim that a new engineer completed this runbook. Final execution outcomes and any unverified clean-machine steps are recorded in `docs/history/reports/STAGE4_TEST_EXECUTION_REPORT.md`.
