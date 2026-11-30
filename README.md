# MediFlow

**AI-assisted clinical documentation with a human in the loop.** A clinician opens a
visit, the patient's intake is recorded (by staff, or through a guided interview), and
MediFlow drafts a SOAP note from the authorized record and a hospital knowledge base.
Every AI statement is checked against the record before anyone sees it, and **a human
reviews every draft**: nothing is finalized, sent or billed without an explicit human
action.

Built as an academic project. It is not deployed and not cleared for clinical use. All
patient data in this repository is synthetic.

## Highlights

- **Grounded generation, not free text.** A sentence or claim the model writes is kept
  only when the patient's own record, or a cited knowledge passage, supports it;
  everything else is withheld and the count is shown. Every prompt version is pinned to
  the SHA-256 of what is sent, and CI fails on an unversioned prompt change.
- **Hybrid retrieval (RAG).** BGE embeddings in Qdrant plus BM25 in Elasticsearch,
  reciprocal-rank fusion, and a cross-encoder reranker with a relevance cut-off, so an
  off-topic question returns nothing instead of a guess.
- **An agent that stops for a human.** A LangGraph pipeline (intake → records →
  knowledge → draft → **human review**) with PostgreSQL checkpoints always halts at review.
- **Secure by default.** A backend-for-frontend (the browser never holds the API token),
  per-request CSP nonces, same-origin checks, a least-privilege database role,
  per-patient access rules, optional OIDC single sign-on with MFA, and an append-only
  audit trail of reads, changes and refused access.
- **Correct under retries and failure.** Idempotency keys on writes, optimistic
  concurrency on editable records, provider back-off and usage budgets, typed errors.
- **Tested like a product.** About 4,100 automated tests: 2,050 offline backend tests,
  1,443 database tests on a throwaway PostgreSQL, 256 acceptance tests (adversarial
  security, connected RAG, lifecycle, transport), 362 frontend unit tests and 20
  Playwright browser tests, including an axe-core WCAG 2.1 AA scan. ruff, mypy
  `--strict` and ESLint gate CI.
- **Audited.** A 51-finding engineering audit in November 2026: 48 findings fixed and
  verified; 3 need infrastructure or owner sign-off
  ([status](reports/independent-project-audit/REMEDIATION_STATUS_20261127.md)).

**Stack:** Python 3.12 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 16 · LangGraph ·
Qdrant · Elasticsearch · Claude via the Anthropic API (OpenAI-compatible providers also
supported) · Next.js 16 · React 19 · MUI 9 · Playwright · Docker · Terraform (AWS, not
deployed)

## Architecture

```
Browser ── Next.js 16 BFF (frontend/) ── FastAPI (backend/) ─┬─ PostgreSQL 16
            session cookie, CSP nonce,     JWT auth, RBAC,    │   records, audit log,
            same-origin checks             patient access     │   LangGraph checkpoints
                                           policy, audit      ├─ Qdrant + Elasticsearch
                                                              │   hybrid knowledge search
                                                              └─ LLM provider (configured)
```

| Part | What it does |
|---|---|
| `frontend/` | Next.js 16 / React 19 / MUI 9 app. A backend-for-frontend: the browser never holds the API token. Every page gets a per-request CSP nonce; state-changing requests must be same-origin. |
| `backend/app/api` | FastAPI routes under `/api/v1`. Idempotency keys on writes, optimistic concurrency (`version`) on editable records. |
| `backend/app/services` | Use cases: patients, visits, intake, documents, billing, pre-visit summaries, clinical proposals, workflows. |
| `backend/app/orchestration` | LangGraph workflow: intake → records retrieval → knowledge retrieval → documentation → **human review** → completion. Model calls run before the database transaction opens. |
| `backend/app/rag` | Hybrid retrieval: BGE embeddings (Qdrant) + BM25 (Elasticsearch), reciprocal-rank fusion, cross-encoder rerank with a relevance cut-off. Re-ingestion builds a new *generation* and switches atomically. |
| `backend/app/llm` | Prompts (version-locked), structured output, and **grounding**: a claim survives only if the record or a cited passage supports it. |
| `backend/app/evaluation` | Offline evaluation, the replay gate over captured model outputs, live-run tooling. |
| `backend/app/model_server` | Optional separate model-serving tier (`python -m app.model_server`): embeddings and reranking behind a token-protected API, used when `MODEL_SERVER_URL` is set. |

### Safety properties worth knowing

- **Grounding before review.** Unsupported claims are withheld and disclosed as missing; patient facts must come from the patient's own record. Each saved draft revision pins its knowledge citations by document version, SHA-256 and index generation.
- **Human in the loop.** The graph stops at review. Approval creates a *draft* document; submission and finalization are separate human actions.
- **Least privilege.** The API logs in as `mediflow_app` (no DDL, no TRUNCATE). Schema changes use a separate owner login (`MIGRATION_DATABASE_URL`), which must point at the same database as `DATABASE_URL`. Audit, revision and decision tables are append-only.
- **Access.** A doctor reads a patient only through an assigned visit or a booked appointment. Reads of patient data are audited.
- **Sessions.** Signed JWTs carry issuer, audience, ID and version. Logout and "sign out everywhere" revoke them, and repeated failed sign-ins lock the account. Optional single sign-on through an OIDC identity provider requires MFA and links only to accounts an administrator created ([docs/operations/SSO.md](docs/operations/SSO.md)).
- **AI provenance.** Every AI output stores the provider, model, prompt version and the SHA-256 of the prompt template that produced it.
- **Observability.** `/api/v1/metrics/prometheus` (scraper token or administrator) exports latency histograms and status counts by route template; OpenTelemetry traces go to an OTLP collector when enabled. Telemetry never carries ids, query strings or exception messages.
- **Prompt discipline.** Every prompt version is pinned to the SHA-256 of what is actually sent (`backend/tests/prompt_versions.lock.json`). Changing a prompt without a new version fails CI.

## Running it locally

Requirements: Python 3.12, Node 22, Docker Desktop. On Windows, use `127.0.0.1` rather
than `localhost` in URLs. `localhost` resolves to IPv6 first, and every new connection
to an IPv4-only container port then waits about 2 s.

**The demonstration stack** (synthetic data, local only) is driven by PowerShell scripts:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo\start-demo.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo\check-demo.ps1
```

See [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md) for the full procedure (use `-Rebuild` after
frontend changes). For operating the disposable stacks, see
[OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md). **Ports 5543 and 5544 are protected
databases:** no migration, test or setup may run against them; the tooling refuses.

**Production-style deployment** (TLS proxy, backups, monitoring, IaC) is described in
[docs/operations/](docs/operations/) with templates under [deploy/](deploy/). Nothing
has been deployed.

## Testing

Backend (from `backend/`):

| Command | What it runs |
|---|---|
| `python run_offline_tests.py` | Database-free suite (the `offline-tests.json` manifest), as CI runs it |
| `python -m phase12_e2e.ephemeral_environment --suite database --evidence-dir <dir>` | Every database test, against a new throwaway PostgreSQL |
| `... --suite connected` / `security` / `lifecycle` / `transport` | Connected API, adversarial security, lifecycle and transport suites |
| `python -m app.evaluation.replay` | Replay gate: captured live model outputs through today's pipeline |
| `python -m app.rag.cli evaluate --max-false-evidence-rate 0` | Golden retrieval set plus negative queries, against live indexes |
| `python -m app.rag.benchmark --concurrency 1,10,50` | Concurrent retrieval latency |

Frontend (from `frontend/`): `npm test`, `npm run lint`, `npm run type-check`,
`npm run contract:check` (UI types against the backend's OpenAPI schema; run
`npm run contract:generate` after backend schema changes), and `npm run e2e`
(Playwright against a throwaway stack; see [docs/testing-e2e.md](docs/testing-e2e.md)).

Database migrations: `alembic upgrade head` then `python -m app.db.setup_checkpoints`,
both run with the owner URL. The API refuses to start on a database that is not at head.

## Documentation map

- [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/adr/](docs/adr/): structure and decisions
- [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md), [OPERATOR_RUNBOOK.md](OPERATOR_RUNBOOK.md), [docs/operations/](docs/operations/): running and operating the system
- [docs/dependency-security-aud036.md](docs/dependency-security-aud036.md): container image findings and the risk ledger
- [reports/independent-project-audit/](reports/independent-project-audit/): the November 2026 audit and its remediation status
- Stage 0 contract (normative, hash-pinned): [RELEASE_SCOPE.md](RELEASE_SCOPE.md), [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md), [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md)
- [docs/history/](docs/history/INDEX.md): earlier status reports (moved byte-for-byte into `docs/history/reports/`) and the Phase 2–12 design narrative ([README-phase-history.md](docs/history/README-phase-history.md))

## Still open

None of these affects the local demo.

| Area | Done | Still open |
|---|---|---|
| Voice intake (FR-001) | Typed intake and the guided intake interview | Recording from the microphone and transcribing it |
| AI draft types (FR-004) | AI-drafted SOAP notes, tested against a live model | AI drafting of consultation summaries and referral letters (both types can already be written by hand) |
| Hospital sign-in | OIDC single sign-on with MFA, tested with local test keys ([SSO.md](docs/operations/SSO.md)) | Connecting and verifying a real hospital identity provider |
| Production readiness | Production Compose stack (TLS proxy, backups, monitoring) and AWS Terraform written; a backup-and-restore drill passed | A staging deployment (nothing has been deployed, and the stack and Terraform have never run against a real environment); load testing, since retrieval is CPU-bound at about 0.8 retrievals/s on an 8-core workstation and p95 ≤ 2 s at 50 concurrent needs GPU or more workers ([RAG_PERFORMANCE.md](docs/operations/RAG_PERFORMANCE.md)); sign-off of the container image risk list ([dependency-security-aud036.md](docs/dependency-security-aud036.md)) |

## Known limitations

- The evaluation's retrieval sets are synthetic and engineering-labelled. The negative-query set is pending clinician review.
