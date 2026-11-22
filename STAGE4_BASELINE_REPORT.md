# Stage 4 baseline — 18 November 2026

Baseline inspected before edits: `master`, HEAD `e9726a6b337feb24e740ef3539d5ceb8163c0637`, GitHub origin `dhruvt19/mediflow`. No staged changes. Thirteen tracked files were already modified; `.github/`, both Dockerfiles, both Docker ignores and the backend entrypoint were untracked. Their original state is preserved in ignored `audit/2026-11-18/stage4-current/baseline-status.txt` and `baseline.patch`. No reset, stash, clean, commit or push was performed. Existing partial work was extended, not discarded.

## Architecture and tooling

Next.js 16.4.6 / React 19.2.8; npm lockfile. Scripts: `npm run type-check`, `npm run lint`, `npm test`, `npm run build`. Node 22.19.0, npm 10.8.3. Python 3.12.2 locally; backend declares Python >=3.11, setuptools/pyproject dependencies, Ruff 0.5.7 and pytest. FastAPI, SQLAlchemy, Alembic, psycopg, LangGraph PostgreSQL checkpoints, in-process MCP, Elasticsearch 8.19.3, Qdrant 1.19.1 and lazy local transformer models are present. API and frontend require separate images. Docker server 29.8.0; Compose 5.5.1.

An untracked `.github/workflows/ci.yml` existed but was not merge enforced. It had invalid service health options, floating backend dependencies, no format-clean baseline, and no negative gate evidence. GitHub branch protection GET returned 404, "Branch not protected". The account has repository administration permission; subsequent enforcement results belong in the R16 report.

## Prerequisites checked against evidence

- R3 PASS: `GIT_CHANGE_AUDIT.md` plus Git history establish the historical boundary. Stage 2 is `ed21ce8`; Stage 3 is `e9726a6`. This Stage 4 tree remains uncommitted, explicitly separate from that boundary.
- R5 PASS (historical): Stage 2 startup logs and database snapshots exist under `audit/2026-11-17/stage2`; startup report records scratch port 5561, schema head and live 200/503/200 probes. Stage 4 repeats container startup on new infrastructure.
- R4 PASS (ownership), security rollout pending: read-only Docker inventory confirms the documented named Elasticsearch/Qdrant containers and existing databases. Shared Elasticsearch remains bound on all interfaces at 9200; shared Qdrant at 6333/6334; SonarQube at 9000. They were not restarted or reconfigured. Compose source and running-container state differ.
- R6 PASS (historical synthetic): `r6-api-e2e.json`, browser screenshots and before/after database snapshots exist. The recorded path ends in a finalized document using FakeLlmClient, not a paid provider or clinical validation.
- R14 PASS (historical): parsed the actual final JUnit XML and selection manifests, rather than relying on tracker labels. Connected: 28 tests, no failures; regression: 2586 tests, one explicit live-provider skip, no failures; security: 215 tests, no failures; lifecycle: 23 tests, no failures. Selection has `match=null`, `isolated_acceptance=true`, schema `phase12_acceptance`. Historical failures remain preserved separately.

## Baseline gaps

The existing API image had exited 3: its installed package resolved the Alembic path under site-packages, so it could not discover the intended migration head. Production database validation accepted missing/weak passwords. Metrics export existed only in the dirty tree and needed validation. The working Ruff format check initially failed on `patient_intake_service.py` and `regression_fixtures.py` (two files). Frontend typecheck fixes already existed in two dirty components; they were retained.

## Safety boundary

**PostgreSQL port 5543 is protected. Do not run test migrations, checkpoint initialization, or disposable-stack setup against this service.** Stage 4 uses a new labelled Compose project and ports 5565/5566, 8086, 9266, 6366 and 3006. No connection, schema inspection, restart or write to 5543 is needed or performed. Other pre-existing databases, `.env` files, volumes and services are retained. Secrets are provisioned only into ignored files. Historical audit reports are unchanged.
