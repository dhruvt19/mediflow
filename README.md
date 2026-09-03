# MediFlow

AI-Powered Healthcare Workflow Automation Platform — academic project.

This repository is built **phase by phase** following the MediFlow Project
Requirement / Roadmap document. Only the phase currently under development is
implemented; later phases are intentionally absent until their turn.

## Current status: Phase 2 — Core MVP Workflow (Manual, No AI)

Phase 1 delivered the foundation (auth, RBAC, config, DB infra, `User`
model). Phase 2 builds the **complete manual clinical workflow** on top of
it — deterministic, human-driven, with no AI/agents/LLMs anywhere in the
stack. That automation is explicitly out of scope until later phases.

The manual workflow implemented in Phase 2:

```
Patient → Encounter → Manual Intake → Manual Clinical Document
   → Pending Review → Doctor Review → Finalize / Reject → Audit Trail
```

Appointments are supported as an independent scheduling feature (PostgreSQL
is the system of record; no external calendar integration).

### What's in Phase 2

- **Patients** — create/retrieve/update, paginated search (admin-managed;
  doctors get read-only access scoped to patients they share an encounter
  with).
- **Encounters** — a patient visit, referencing both the patient and an
  **assigned doctor**. Lifecycle: `scheduled → in_progress → completed`,
  with `cancelled` reachable from either open state.
- **Intake records** — manually entered structured fields per encounter
  (chief complaint, allergies, medications, notes). No OCR/NLP/AI.
- **Clinical documents** — manually authored/edited documents with a
  server-enforced state machine (see diagram below), optimistic-concurrency
  protected.
- **Human review** — submit for review, doctor finalizes or rejects (with a
  required, non-empty reason).
- **Appointments** — scheduling with service-layer overlap/double-booking
  prevention, backed by a DB-level PostgreSQL `EXCLUDE` constraint.
- **Audit trail** — append-only `audit_events` table, admin-only read
  access, DB-trigger-enforced immutability, written in the same DB
  transaction as the domain mutation it records.
- **Idempotency** — `Idempotency-Key`-based protection for state-changing
  endpoints, backed by a DB-level `UNIQUE` constraint (not just an
  application-level check-then-insert).
- **RBAC** — Phase 1's role dependencies extended to every new resource;
  unauthorized cross-tenant access returns `404` (see decisions below).

No AI/LangGraph/agents, no external integrations, no microservices, and no
Phase 3+ functionality exist yet — those belong to later phases.

## Confirmed Phase 2 design decisions

These were raised as open questions during planning and confirmed before
implementation began:

1. **`rejected → drafted` transition** — allowed, with **no cap** on how
   many times a document can be rejected and reopened. There is no AI in
   Phase 2 to loop pathologically; regeneration limits are a Phase 7
   concern for AI-generated drafts, not a Phase 2 concern for
   human-authored ones.
2. **Doctor-assignment access scoping (encounters)** — a doctor may only
   access encounters where they are `assigned_doctor_id`. This cascades to
   intake records and clinical documents (both scoped through their parent
   encounter) and to appointments (scoped by `doctor_id`). Admins can
   access any record. Doctors are both drafter *and* approver of documents
   on their own encounters — there is no separate "reviewer" role in
   Phase 2.
3. **403 vs. 404 for unauthorized access** — **404** (non-disclosing)
   consistently, for every resource type. A doctor probing another
   doctor's encounter/document/appointment ID cannot distinguish "doesn't
   exist" from "exists but isn't yours."
4. **Audit enforcement layer** — enforced at **both** layers: the
   application never exposes an update/delete endpoint for audit events,
   *and* a PostgreSQL trigger (`audit_events_immutable`) rejects any
   `UPDATE`/`DELETE` against the table at the database level, so the
   append-only guarantee holds even if a future endpoint accidentally
   allowed it. This is "append-only" / "tamper-resistant," not "immutable"
   in the cryptographic sense — no local PostgreSQL table can honestly
   claim that.

## Clinical document state machine

```
                 ┌─────────────┐
        ┌───────▶│   drafted   │◀───────┐
        │        └──────┬──────┘        │
        │               │ submit        │ reopen
        │               ▼               │
        │        ┌──────────────┐       │
        │        │pending_review│───────┘
        │        └───┬──────┬───┘
        │   finalize │      │ reject (reason required)
        │            ▼      ▼
        │     ┌───────────┐ ┌──────────┐
        │     │ finalized │ │ rejected │
        │     └───────────┘ └──────────┘
        │ (finalized and pending_review are both reachable
        │  only via the transitions drawn above — no other
        └─ edges exist; e.g. finalized → drafted is invalid)
```

Valid transitions (enforced server-side in `ClinicalDocumentService`,
`app/services/clinical_document_service.py`):

| From             | To               | Trigger                     |
|------------------|-------------------|------------------------------|
| `drafted`        | `pending_review`  | submit for review            |
| `pending_review` | `finalized`       | doctor finalizes             |
| `pending_review` | `rejected`        | doctor rejects (reason req.) |
| `rejected`       | `drafted`         | reopen for editing           |

Every other transition (e.g. `finalized → drafted`, `finalized →
rejected`, `drafted → finalized`) is rejected with `409 Conflict` /
`422 Unprocessable Entity` as appropriate. `finalized` and `rejected` (while
staying rejected) are otherwise terminal.

**Concurrency:** `clinical_documents.version` is an optimistic-locking
column. Every transition/edit request must supply the version it read; the
repository's `UPDATE ... WHERE id = ? AND version = ?` only succeeds if no
other transaction has moved the row first. A losing concurrent request gets
a clean `409 Conflict`, never silent data loss. Verified by
`tests/test_clinical_documents.py::test_concurrent_finalize_and_reject_race`
using two real threads and two real DB sessions (`raw_session_factory`),
not sleeps.

## Appointment overlap prevention

Appointments are validated for invalid time ranges (end ≤ start) and
required references at the schema/service layer. Double-booking the same
doctor for overlapping time windows is enforced **twice**:

1. **Service layer** — an explicit overlap query before insert
   (`AppointmentRepository.find_overlapping`), giving a friendly
   `409 Conflict` / domain error in the common case.
2. **Database layer** — a PostgreSQL `EXCLUDE USING gist` constraint (via
   the `btree_gist` extension) on `(doctor_id, tsrange(scheduled_start,
   scheduled_end))`, which is the actual race-safety guarantee: two
   concurrent requests that both pass the service-layer check (TOCTOU) will
   still have one rejected at the DB level with an `IntegrityError`, which
   the service maps back to a clean `409`. Verified by
   `tests/test_appointments.py::test_concurrent_overlapping_appointments_only_one_succeeds`
   using two real threads.

```
Doctor's day  ──────────────────────────────────────────▶
Appt A:            [=========]
Appt B (rejected):      [========]        ← overlaps A, rejected
Appt C (ok):                        [====] ← no overlap, allowed
```

## Audit trail transaction guarantee

`AuditService.record()` never opens or commits its own session — it always
reuses the same SQLAlchemy session/transaction the calling domain service is
already using. Every mutating API endpoint runs through
`IdempotencyService.run()`, which owns the single `commit()`/`rollback()`
for the whole request: idempotency-key bookkeeping, the domain mutation,
and the audit event all commit — or roll back — together.

This is verified concretely, not just asserted in a comment: see
`tests/test_audit_rollback.py`, which forces a domain mutation to fail
*after* its audit event would have been written, and asserts neither the
mutation nor the audit event persisted.

## Repository layout

```
Mediflow/
├── backend/            FastAPI application, tests, Alembic migrations
│   ├── app/
│   │   ├── api/v1/         Thin route handlers (endpoints/) + router wiring
│   │   ├── schemas/        Pydantic request/response models
│   │   ├── services/       Business logic (Patient/Encounter/Intake/
│   │   │                   ClinicalDocument/Appointment/Audit/Idempotency)
│   │   ├── repositories/   Persistence/query layer
│   │   ├── models/         SQLAlchemy ORM models + enums
│   │   ├── dependencies/   FastAPI DI (auth, RBAC, services, db session)
│   │   └── core/           Config, exceptions, logging
│   ├── alembic/versions/   One migration per schema change
│   └── tests/              pytest suite (unit, API integration, concurrency)
├── frontend/           Next.js application (App Router)
│   ├── app/                Pages (Server Components) + API proxy routes
│   ├── components/         Client components (forms, tables, actions)
│   └── lib/                Shared types, backend fetch helpers, hooks
├── docker-compose.yml  Local PostgreSQL for development
└── .env.example        Shared Postgres credentials for docker-compose
```

## Prerequisites

- Python 3.11+
- Node.js 18+
- Docker Desktop (for local PostgreSQL) — or a local PostgreSQL 14+ instance
  if Docker is unavailable on your machine. The `btree_gist` extension must
  be available (bundled with standard PostgreSQL `contrib`); migrations
  create it automatically via `CREATE EXTENSION IF NOT EXISTS btree_gist`.

## Getting started

### 1. Start PostgreSQL

```bash
cp .env.example .env
docker compose up -d
```

If Docker is not available, point `backend/.env`'s `DATABASE_URL` at any
local PostgreSQL 14+ instance instead. Phase 2 also needs a **second,
disposable database for tests** (see Testing below) — do not run tests
against your development database.

### 2. Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS/Linux
pip install -e ".[dev]"
cp .env.example .env               # then edit values as needed
alembic upgrade head
uvicorn app.main:app --reload
```

API docs (OpenAPI/Swagger): http://localhost:8000/docs

#### Environment variables (`backend/.env`)

| Variable                      | Purpose                                          |
|--------------------------------|---------------------------------------------------|
| `APP_ENV`                      | `development` / `test` / `production`             |
| `APP_NAME`                     | Display name used in logs                          |
| `LOG_LEVEL`                     | Root log level                                     |
| `DATABASE_URL`                  | SQLAlchemy connection string for the app database  |
| `JWT_SECRET_KEY`                | HMAC secret for signing access tokens              |
| `JWT_ALGORITHM`                 | JWT signing algorithm (default `HS256`)            |
| `ACCESS_TOKEN_EXPIRE_MINUTES`   | Access token lifetime                              |
| `BACKEND_CORS_ORIGINS`          | Comma-separated allowed frontend origins           |

#### Database migrations

```bash
alembic upgrade head        # apply all migrations
alembic downgrade -1        # roll back the most recent migration
alembic history              # list migrations
```

Every Phase 2 migration has been spot-checked with `upgrade head` followed
by `downgrade -1` on a fresh database during development. Migrations added
in Phase 2: `patients`, `encounters`, `intake_records`,
`clinical_documents` (incl. `version` column), `appointments` (incl.
`btree_gist` extension + `EXCLUDE` constraint), `audit_events` (incl.
immutability trigger), `idempotency_keys` (incl. unique constraint).

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

App: http://localhost:3000

Frontend quality checks:

```bash
npm run type-check
npm run lint
npm run build
```

## Testing

Backend tests run against a **dedicated, disposable** PostgreSQL database —
never the development database. Configure it via `backend/.env.test`
(copy from `.env.test.example` if present, or set `TEST_DATABASE_URL`
directly):

```bash
# backend/.env.test
TEST_DATABASE_URL=postgresql+psycopg://mediflow:change-me@localhost:5432/mediflow_test
```

Run the suite:

```bash
cd backend
pytest -v
```

Run linting/formatting:

```bash
ruff check .
ruff format --check .
```

Phase 2 test coverage includes, per domain: create/retrieve/update,
authorization, validation, pagination boundaries, an explicit **IDOR test**
per resource type, the clinical-document **state machine** (valid and
invalid transitions, required rejection reason), a **concurrent-transition
race test** using real threads, appointment **overlap rejection**
(application-level and a real concurrent DB-level race), the **audit
rollback** test described above, and **concurrent duplicate-request**
idempotency tests that exercise the DB unique constraint (not just
sequential duplicates). All existing Phase 1 auth/RBAC tests still pass
alongside the new suite.

## Manual end-to-end workflow

Once both servers are running, the full Phase 2 acceptance workflow is
reachable from the browser:

```
Login → Dashboard → Patients → New patient → Patient detail
  → New encounter → Encounter detail → Record intake
  → New clinical document → (as the assigned doctor) Submit for review
  → Finalize or Reject → View resulting document state
  → (as admin) Audit trail → confirm the events were recorded
```

Every mutation goes through the real stack: Next.js Server/Client
Components → Next.js API proxy routes (forwarding the session cookie and an
`Idempotency-Key`) → FastAPI → PostgreSQL. The frontend never talks to
Postgres directly, and the backend remains the sole authority on
authorization and business rules — the frontend only hides controls a user
couldn't use anyway.

## Roles

Phase 2 continues with the two Phase 1 roles: `doctor` and `admin`.
Administrators manage patients, encounters, and appointments; doctors
author, submit, review, and finalize/reject clinical documents on
encounters assigned to them. Additional roles will be introduced in later
phases as required by the roadmap document.

## Known limitations (Phase 2)

- No AI-assisted document drafting, summarization, or extraction — that is
  Phase 7+.
- No calendar/hospital-system integration for appointments — PostgreSQL is
  the sole system of record.
- Idempotency is enforced per state-changing endpoint via a DB-unique
  `idempotency_keys` table, not a distributed idempotency platform; this is
  appropriate for the current modular-monolith scale.
- Audit trail is append-only/tamper-resistant at both the API and DB layer,
  but no cryptographic chaining/hash-linking of events has been
  implemented (not required by the Phase 2 scope).
- Observability (correlation IDs are attached to log lines; there is no
  metrics/tracing stack) is intentionally minimal — a full stack belongs to
  a later phase.
