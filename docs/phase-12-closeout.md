# Phase 12 academic delivery and demonstration

This guide describes the current implementation, not a production healthcare
deployment certification. Use synthetic people and clinical records only.
The model proposes documentation and workflow assistance; authorized humans
retain assessment, treatment, review, and finalization responsibilities.

## Environment and setup

The backend declares Python >=3.11; Phase-12 acceptance uses Python 3.12.
Next.js 16 requires Node >=20.9; Node 22.19 was used for closeout.
Install the declared backend development dependencies and use `npm ci` in
`frontend` with the checked-in lockfile. Copy the environment examples into
ignored local files and replace development placeholders for the intended host.
Never publish credentials, tokens, prompts, real patient data, or local `.env` files.

For a **fresh isolated development installation**, follow README setup:
configure PostgreSQL, apply Alembic once to that new database, ingest the knowledge
corpus with the existing knowledge CLI, then start FastAPI and Next.js.
The README's Qdrant/Elasticsearch sections describe ingestion and required local
embedding/reranker models. `python -m app.rag.cli --help` lists the actual CLI.
Configure and initialize the separate MF-05 quota store as described in
`docs/mf05-usage-controls.md` before restarting the API. Use
`uvicorn app.main:app --reload --no-proxy-headers` from `backend` and `npm run dev`
from `frontend`. The application, not Uvicorn, owns forwarded-address trust.
Default local ports are PostgreSQL 5432, Qdrant 6333/6334, Elasticsearch 9200,
FastAPI 8000, and Next.js 3000. SonarQube 9000 is optional.

Root Compose is local development infrastructure with development passwords,
disabled Elasticsearch security, and optional anonymous SonarQube access.
It is not a production deployment configuration. Review port exposure and
existing volume identity before starting any service. Do not run broad Compose
startup against this workstation's historical PostgreSQL containers/volumes.

The existing Phase-12 service is separate: `mediflow-phase12-test-pg`, bound to
`127.0.0.1:5543`, database `mediflow_test`, user `mediflow`, PostgreSQL 16.15,
Alembic head `5a1f8c3b7d29`, checkpoint namespace `phase12_contract_full`.
The guarded runner validates existing schema and package checkpoint migrations.
Never migrate/reset it or run ordinary application startup against it:
normal `GraphRuntime.create()` calls `PostgresSaver.setup()`.

## Roles

Public registration creates doctors only. Administrator creation is an explicit
trusted operator operation on the selected development database:

```powershell
# From backend, after verifying the configured development database identity.
.venv/Scripts/python.exe -m app.provision_admin --email demo-admin@example.com --full-name "Synthetic Demo Admin"
```

The CLI prompts for the password; it does not initialize schema. Provision a
synthetic doctor through registration, then authenticate each role normally.
Administrators manage intake/patients/encounters; assign the encounter to the
doctor who will review it. Backend relationships enforce authorization; hidden
frontend controls are convenience, not security enforcement.

## Demonstration sequence and actual boundaries

1. Authenticate as a synthetic admin, create/select a synthetic patient, create
   an encounter assigned to the synthetic doctor, and record encounter intake.
2. The patient interview UI/API also supports identification, symptom questions,
   review and completion. Interview completion does **not** automatically link an
   encounter IntakeRecord. Transfer the reviewed chief concern through the
   supported administrative encounter-intake path explicitly.
3. Open the patient's Pre-Visit Copilot to generate/review the summary and
   clinical proposals. Proposal decisions are recorded assistance decisions;
   they do not autonomously execute treatment or workflow actions.
4. Open encounter AI documentation to start its workflow. Authorized PostgreSQL
   retrieval and Hybrid RAG provide records and cited knowledge. Inspect the
   checked sections, provenance, missing information and revision history.
   Insufficient/unsupported material must be withheld; knowledge alone cannot
   establish a patient-specific clinical fact.
5. The assigned doctor approves, rejects, or requests bounded regeneration.
   Approval persists a **drafted** clinical document. Open that document, submit
   it for review, and finalize/reject through explicit document controls.
6. Execute eligible deterministic actions through
   `POST /api/v1/workflows/{workflow_id}/actions` using its declared request schema
   in OpenAPI. There is no dedicated action-execution UI claim. The API enforces
   approved workflow/document identity, actor access and idempotency.
7. Inspect persisted resources and the admin audit trail; compare independent
   checkpoint reads in the connected tests. Demonstrate unauthorized encounter
   substitution, invalid transitions, terminal rejection, bounded regeneration,
   action-before-approval rejection and identical-key replay using the existing
   synthetic tests below.

The UI has role navigation, patient/encounter pages, a scoped document queue,
draft/revision review and manual document transitions. Automated component/build
checks do not replace a live browser usability/accessibility rehearsal.
New workflow shell controls have limited direct component-test coverage.

Development AI generation requires configured provider credentials. Empty
credentials are rejected; there is no development demo fallback to a fake model.
Do not enable a live provider to reproduce acceptance. The guarded synthetic
workflow uses the existing test-mode fake boundary while real PostgreSQL and
Hybrid RAG remain in use. This is the reproducible provider-free demonstration.

## Guarded backend verification

From `backend`, with the existing `.venv` and explicitly configured `.env.test`:

```powershell
$env:PYTHONPATH=(Get-Location).Path
$env:PHASE12_EVIDENCE_DIR="$env:TEMP/mediflow-review-connected"
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite connected --evidence-dir $env:PHASE12_EVIDENCE_DIR
$env:PHASE12_EVIDENCE_DIR="$env:TEMP/mediflow-review-regression"
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite regression --evidence-dir $env:PHASE12_EVIDENCE_DIR
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
```

Use a fresh evidence directory per run and capture stdout/stderr and exit status.
JUnit and database invariants are emitted there. The runner disables live-provider
flags, uses existing checkpoint storage, guards schema setup/destruction, cleans
only owned mutable records, and retains audit/revision/checkpoint evidence and
necessary foreign-key parents. It loads neither legacy schema-reset conftest nor
its shared transaction fixtures. See `backend/phase12_e2e/README.md` for details.

From `frontend`:

```powershell
npm.cmd run type-check
npm.cmd run lint
npm.cmd test -- --pool=threads --maxWorkers=2
npm.cmd run build
```

On this Windows host the default fork pool timed out before tests executed;
two thread workers completed all 60 tests with isolation retained. This command
does not suppress assertions or retry individual attacks. Preserve failed runs.

## Acceptance limits and remaining debt

The current assertion lexicon is 1.2.0 and default evaluation dataset is 1.4.0.
Old datasets/baselines remain historical; lexicon changes require compatible
measurement provenance. Parenthetical clinical content, signed/compact/multiple
measurements and temporal scope are checked through the shared assertion cascade.
Ambiguous whole sections fail closed. The instruction grammar is bounded English
grammar, not a universal or multilingual clinical reasoning system.

Configured scoped Pylint still has 50 baseline diagnostics. Complexity/size debt
and test cleanup/inference warnings are explicitly recorded in closeout evidence;
no blanket suppression or broad refactor is authorized by this guide.
Operational metrics are process-local with no external exporter or dashboard.
The old Sonar report is historical, not a current clean security scan.

Live providers, production deployment, operational backup/restore, monitoring,
real clinical use and end-to-end browser rehearsal remain unverified. Production
JWT defaults are rejected, but the default database URL and local Compose
credentials still require explicit secure deployment configuration. Automated
academic acceptance does not establish regulatory compliance or clinical safety.
