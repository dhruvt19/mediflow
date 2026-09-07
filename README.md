# MediFlow

AI-Powered Healthcare Workflow Automation Platform — academic project.

This repository is built **phase by phase** following the MediFlow Project
Requirement / Roadmap document. Only the phase currently under development is
implemented; later phases are intentionally absent until their turn.

## Current status: Phase 4 — Real Records Retrieval Agent

Phase 1 delivered the foundation (auth, RBAC, config, DB infra, `User`
model). Phase 2 built the **complete manual clinical workflow** — patients,
encounters, intake, clinical documents, appointments, audit, idempotency.
Phase 3 added a **durable LangGraph orchestration layer** with mocked
agent nodes. Phase 4 replaces **only** the Records Retrieval mock with a
real, RBAC-scoped PostgreSQL retrieval service. Knowledge retrieval,
documentation, and workflow action remain mocked. Real AI, RAG, vector
search, and external integrations remain out of scope until later phases
(5+). See [Phase 4 — Real Records Retrieval Agent](#phase-4--real-records-retrieval-agent)
below.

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

No real AI/LLM/RAG, no external integrations, and no microservices exist —
Phase 3 (below) adds LangGraph *orchestration* with mocked agent nodes only;
real agent intelligence belongs to later phases (4+).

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

## Phase 3 — Orchestration Skeleton with Mocked Agents

Phase 3 introduced production-grade **LangGraph orchestration** inside the
existing FastAPI modular monolith. Phase 4 (above) later replaced the
Records Retrieval mock; the rest of this section describes the Phase 3
skeleton as shipped. Knowledge retrieval, documentation, and workflow
action remain mocked.

Phase 3 introduces production-grade **LangGraph orchestration** inside the
existing FastAPI modular monolith. It is an infrastructure/orchestration
phase, not an AI phase: every "agent" node is a deterministic mock that
establishes the contract later phases will implement behind.

```
Next.js → FastAPI → WorkflowOrchestrationService → LangGraph (GraphRuntime)
                                                  → Domain Services (Phase 2)
                                                  → PostgreSQL
```

### 1. Architecture

`app/orchestration/` is a new internal module, not a separate service:

| File              | Responsibility                                                        |
|--------------------|------------------------------------------------------------------------|
| `state.py`         | `WorkflowState` (`TypedDict`), `WorkflowStage`/`ReviewDecision` enums   |
| `identifiers.py`    | Deterministic `workflow_id`/`thread_id` derivation                     |
| `contracts.py`      | `Protocol` interfaces for each mocked agent service                    |
| `mocks.py`          | Deterministic mock implementations of those protocols                  |
| `nodes.py`          | Thin LangGraph node functions (node → service → typed state update)    |
| `graph.py`          | `GraphFactory` — the single composition root that builds/compiles the graph |
| `runtime.py`        | `GraphRuntime` — process-scoped connection pool + checkpointer + graph |

`WorkflowOrchestrationService` (`app/services/workflow_orchestration_service.py`)
is the only caller of `GraphRuntime`; API endpoints never touch LangGraph
directly, and authorization is enforced there via the same
`EncounterService.get_scoped_encounter()` choke point Phase 2 already uses
— the graph itself is never treated as a public API surface.

### 2. Workflow graph

```
START
  │
  ▼
intake ──error──▶ failed (END)
  │ ok
  ▼
records_retrieval (MOCK)
  │
  ▼
knowledge_retrieval (MOCK)
  │
  ▼
documentation (MOCK)
  │
  ▼
human_review ──interrupt()── genuine pause, durably checkpointed
  │
  ├── reject ──▶ rejected (END)
  │
  └── approve
       │
       ▼
workflow_action (MOCK)
       │
       ▼
completed (END)
```

Every node is thin: it reads typed state, calls one mock service (or, for
`intake`, does one read-only primary-key lookup), and returns a partial
state update — no HTTP handling, no auth, no complex business rules inside
a node (spec Section 33).

**Mock boundaries (explicit):**

| Node                 | Mock service                     | Phase that replaces it |
|----------------------|-----------------------------------|-------------------------|
| `records_retrieval`  | `MockRecordsRetrievalService`     | Phase 4                 |
| `knowledge_retrieval` | `MockKnowledgeRetrievalService`  | Phase 5 (Hybrid RAG)     |
| `documentation`       | `MockDocumentationService`      | Phase 6 (LLM)            |
| `workflow_action`     | `MockWorkflowActionService`     | Phase 8 (MCP Gateway)    |

Every mock result is a clearly labeled `TypedDict` (e.g.
`RecordsRetrievalResult`) containing a string like `"MOCK RECORDS
RETRIEVAL — PHASE 3"` — never real clinical content, never an LLM call.
**`documentation` never writes to the `clinical_documents` table**
(confirmed design decision): it returns a mock payload purely inside
LangGraph's own checkpointed state. Real `ClinicalDocument` creation
remains a Phase 2 manual action until Phase 6.

### 3. Graph state (orchestration state, not a second clinical database)

`WorkflowState` (`TypedDict`) holds **IDs and derived orchestration
metadata only** — never copies of ORM entities:

```python
workflow_id, encounter_id, patient_id, intake_id, clinical_document_id
current_stage: WorkflowStage        # stored as .value (plain str) — see below
human_review_decision: ReviewDecision | None
records_context, knowledge_context, documentation_context, workflow_action_result
correlation_id, error
```

Enum members (`WorkflowStage`, `ReviewDecision`) are stored as their plain
string `.value`, not as enum instances — LangGraph's checkpoint serializer
warns on/blocks unregistered custom types across versions, and a plain
string is both forward-compatible and trivially JSON-serializable.
Patient/Encounter/IntakeRecord/ClinicalDocument remain the Phase 2 source
of truth; the graph never duplicates their data.

### 4. Workflow ID vs. thread ID

**Confirmed design decision (no `workflow_executions` table):**
`workflow_id` is derived **deterministically** from `encounter_id`:

```python
WORKFLOW_ID_NAMESPACE = uuid.UUID("c9c3d3d0-3b9e-4c1e-9c1a-8e6a2c9a2f10")  # fixed, in identifiers.py
workflow_id = uuid.uuid5(WORKFLOW_ID_NAMESPACE, str(encounter_id))
```

The LangGraph `thread_id` is simply `str(workflow_id)`. This means:

- One encounter ↔ exactly one workflow, with no separate identity table to
  keep in sync.
- Looking up "does this workflow belong to this doctor's encounter" reads
  the workflow's own persisted `encounter_id` out of `get_state()` and then
  re-runs it through `EncounterService.get_scoped_encounter()` — MediFlow's
  authorization decision is never made by inspecting LangGraph's internal
  checkpoint schema directly (Section 25's "graph is not a public API"
  principle applied to internals too).
- Resuming always targets the same stable `thread_id` — never a freshly
  generated one.

### 5. PostgreSQL checkpointing

`GraphRuntime` (`app/orchestration/runtime.py`) owns:

- A `psycopg_pool.ConnectionPool` opened against the **same**
  `DATABASE_URL` from centralized `Settings` (translated to a plain libpq
  DSN) — no second database, no duplicated credentials.
- A `PostgresSaver` (sync — see decision #3 below) built on that pool.
- `checkpointer.setup()`, called once at startup, idempotently creating
  LangGraph's own `checkpoints`/`checkpoint_writes`/`checkpoint_blobs`/
  `checkpoint_migrations` tables. **This is not managed by Alembic** — it
  is a separate, library-owned schema lifecycle (spec Section 42), invoked
  from `GraphRuntime.create()`.
- The one compiled `StateGraph` for the whole process, built by
  `GraphFactory`.

**Lifecycle:** created once in FastAPI's `lifespan` (`app/main.py`) and
stored on `app.state.graph_runtime`; closed on shutdown. Never created
per-request, never a bare module-level global — reached through
`request.app.state` and the `get_graph_runtime`/
`get_workflow_orchestration_service` dependencies, exactly like every
other Phase 2 service dependency.

### 6. Human-in-the-loop interrupt / resume

`human_review_node` calls LangGraph's `interrupt()` with a small,
JSON-serializable payload:

```json
{
  "type": "human_review_required",
  "workflow_id": "...",
  "encounter_id": "...",
  "clinical_document_id": null,
  "message": "Review required before workflow can continue."
}
```

No ORM object, no unnecessary clinical data. Resuming translates the API's
`approve`/`reject` decision into `Command(resume=decision.value)`.
**Re-execution safety:** every node upstream of the interrupt (`intake`,
`records_retrieval`, `knowledge_retrieval`, `documentation`) is
side-effect-free with respect to anything outside LangGraph's own
checkpointed state — `intake` performs exactly one read-only lookup, the
three mocks call a pure function — so LangGraph re-running them on resume
is provably safe, not "safe by accident."

### 7. API endpoints

| Method | Path                              | Purpose                                   |
|--------|------------------------------------|---------------------------------------------|
| POST   | `/api/v1/workflows`                | Start a workflow for an encounter (`Idempotency-Key` supported) |
| GET    | `/api/v1/workflows/{workflow_id}`  | Read current status + pending review payload |
| POST   | `/api/v1/workflows/{workflow_id}/resume` | Apply an `approve`/`reject` decision  |

Responses are explicit Pydantic schemas (`WorkflowPublic`,
`HumanReviewRequestPublic`) — never a raw dict, never a raw LangGraph
`StateSnapshot`. `WorkflowStatus` is **orchestration** status
(`created | running | waiting_for_human_review | completed | rejected |
failed`) — a separate concept from `ClinicalDocumentStatus`, which Phase 2
continues to own exclusively.

### 8. Authorization

Identical to Phase 2: doctor → only encounters assigned to them; admin →
unrestricted. Enforced once, in `WorkflowOrchestrationService`, on every
single entry point (start / get / resume) via
`EncounterService.get_scoped_encounter()` — never re-implemented inside a
node. Explicit IDOR tests exist for all three operations
(`tests/test_orchestration_workflow.py`).

### 9. Audit integration

Reuses the existing `AuditService` — no second audit mechanism. New
`AuditAction` members: `workflow.started`, `workflow.human_review_decided`,
`workflow.completed`, `workflow.rejected`, `workflow.failed`. Metadata is
identifiers + decision only, never raw graph state.

### 10. Idempotency

`POST /workflows` reuses the existing `Idempotency-Key`/`IdempotencyService`
mechanism (same as every other Phase 2 mutating endpoint) — a retried start
request returns the original response rather than starting a second
workflow. `POST /workflows/{id}/resume` is **deliberately not** wrapped in
that HTTP mechanism (resume isn't a "replay the same request" concept the
way "start" is); instead it is protected by the transaction-scoped
Postgres advisory lock described in the concurrency section below.

### 11. Concurrency — observed, not assumed (spec Sections 31, 55)

A manual probe against the real installed `langgraph-checkpoint-postgres`
proved that `PostgresSaver` provides **no mutual exclusion** across two
concurrent `graph.invoke(Command(resume=...))` calls for the same
`thread_id`: both calls ran the human-review → workflow_action → completed
path independently to completion, producing **two full, divergent
checkpoint chains** for one workflow. This was a real bug, not a
theoretical risk.

**Fix:** `WorkflowOrchestrationService._acquire_workflow_lock()` takes a
`pg_advisory_xact_lock`, keyed by `workflow_id`, scoped to the request's
own SQLAlchemy transaction (released automatically on commit/rollback —
no manual unlock path, no new table needed, consistent with the "no
`workflow_executions` table" decision). The second concurrent request
blocks until the first commits, then observes the already-updated state
and is cleanly rejected with `WorkflowNotResumableError` (409) instead of
re-running the graph. Verified by
`tests/test_orchestration_concurrency.py::test_concurrent_resume_only_one_winner`
using two real threads, two real DB sessions, and an assertion on the
actual checkpoint history (`workflow_action`/`completed` each appear
**exactly once**, not twice) — the same pattern as Phase 2's
`test_concurrent_finalize_and_reject_race_only_one_wins`.

### 12. Sync execution (design decision)

Phase 1/2 are fully synchronous (sync SQLAlchemy `Session`, sync FastAPI
route handlers via `def`, not `async def`). LangGraph's PostgreSQL
checkpointer is available as both `PostgresSaver` (sync) and
`AsyncPostgresSaver`. **Sync was chosen** to stay consistent with the
existing codebase rather than introducing a second concurrency model for
one new module — `GraphRuntime.start()`/`resume()`/`get_state()` all call
the synchronous `graph.invoke()`/`graph.get_state()`.

### 13. Error handling

New `AppError` subclasses distinguish every Phase 3 failure mode:
`WorkflowNotFoundError` (404), `WorkflowAlreadyExistsError` (409),
`WorkflowNotResumableError` (409), `WorkflowRejectionReasonRequiredError`
(400), `WorkflowExecutionError` (500, wraps unexpected LangGraph/DB
failures without leaking a traceback). A failed `intake` node sets
`current_stage=failed`/`error` in state rather than silently proceeding
with fabricated success (spec Section 27).

### 14. Testing

| File                                       | Covers                                                             |
|---------------------------------------------|----------------------------------------------------------------------|
| `tests/test_orchestration_unit.py`          | Identifiers, mocks, routing functions, schema validation             |
| `tests/test_orchestration_workflow.py`      | Start/resume/reject, IDOR, admin-vs-doctor, audit events, idempotency |
| `tests/test_orchestration_durability.py`    | **Process-restart durability** — see below                           |
| `tests/test_orchestration_concurrency.py`   | Real concurrent-resume race — see above                              |

**Process-restart durability** is the primary Phase 3 acceptance
criterion: the test starts a workflow through the real HTTP API, confirms
it durably pauses at `human_review`, then builds a **brand-new,
independent** `GraphRuntime` (new connection pool, new `PostgresSaver`, new
compiled graph object — simulating the whole process restarting) against
the same PostgreSQL database, resumes with the *same* `thread_id`, and
confirms execution continues from `human_review` onward (not from
`START`) to `completed`. This proves real PostgreSQL persistence, not an
in-memory checkpointer or a hand-rolled "current node" variable.

**Test isolation note:** most Phase 2 tests share one SAVEPOINT-backed
SQLAlchemy transaction per test (`db_session`/`client` fixtures), rolled
back at teardown. `intake_node` intentionally opens its **own** independent
`SessionLocal()` (a node cannot close over a single request-scoped
`Session` — the compiled graph is process-scoped infrastructure). In
production this is harmless (every real request commits normally); in this
test harness it would otherwise make that data invisible to the node's
separate connection, so `tests/conftest.py`'s `db_session` fixture
monkeypatches `app.orchestration.nodes.SessionLocal` to a sessionmaker
bound to the **same** connection for the duration of each test — the node
still opens its own `Session` object (same production code path), it just
shares the test's transaction instead of racing a second real connection
against data that was never actually committed.

The whole suite (`_shared_graph_runtime`, a session-scoped fixture) reuses
one real `GraphRuntime`/connection pool across ordinary tests to avoid
paying pool-creation + `checkpointer.setup()` cost per test; the two tests
that specifically need an independently constructed runtime (durability,
concurrency) build their own via `GraphRuntime.create(...)` /
`raw_session_factory`.

### 15. Known Phase 3 limitations (by design)

- No real LLM, RAG, embeddings, vector DB, Elasticsearch, MCP, or external
  system integration — every "agent" is a deterministic mock (Section 2 of
  the phase spec).
- No `workflow_executions` table — workflow identity/status is derived
  live from the checkpointer's own state via `get_state()`, keyed by a
  deterministic `workflow_id`.
- Workflow authorization derives `encounter_id` from checkpointed
  LangGraph state via `get_state()` rather than a dedicated lookup table.
  This couples authorization to the checkpointer's public state API (and,
  by extension, to how that state is persisted). This is a **deferred
  architectural decision**, not merely an implementation detail; revisit
  during Phase 9 (RBAC/audit hardening).
- The `documentation` mock never mutates `clinical_documents` — that
  remains a Phase 2 manual action until Phase 6 makes it real.
- `human_review` approval never auto-finalizes a `ClinicalDocument` —
  Phase 2's own state machine/service remains the only path to
  `finalized`.
- Retry/backoff infrastructure was intentionally not built — a failed node
  surfaces `WorkflowExecutionError`/`current_stage=failed` rather than
  silently retrying (Section 27 — "do not implement complex retry
  infrastructure in Phase 3").

## Phase 4 — Real Records Retrieval Agent

Phase 4 is the first real agent behavior in MediFlow. It replaces the
Phase 3 `MockRecordsRetrievalService` with a production
`RealRecordsRetrievalService` that reads authorized patient/encounter
records from PostgreSQL. The agent is **not autonomous**: it does not
diagnose, recommend treatment, interpret clinical information, or call an
LLM. It retrieves existing records only.

### 1. Objective

Swap the Records Retrieval node from mock → real while preserving the
Phase 3 graph contract. The live graph is:

```
START
  │
  ▼
intake ──error──▶ failed (END)
  │ ok
  ▼
records_retrieval (REAL, PostgreSQL, RBAC-scoped)
  │
  ▼
knowledge_retrieval (MOCK)
  │
  ▼
documentation (MOCK)
  │
  ▼
human_review ──interrupt()── genuine pause, durably checkpointed
  │
  ├── reject ──▶ rejected (END)
  │
  └── approve
       │
       ▼
workflow_action (MOCK)
       │
       ▼
completed (END)
```

### 2. Architecture

```
Next.js
    ↓
FastAPI
    ↓
WorkflowOrchestrationService
    ↓
LangGraph (GraphRuntime / GraphFactory)
    ↓
Records Retrieval Node (thin)
    ↓
RecordsRetrievalService Protocol
    ↓
RealRecordsRetrievalService
    ↓
EncounterService.get_scoped_encounter()   ← authorize FIRST
    ↓
Existing Phase 2 repositories (plus focused list/lookup methods)
    ↓
PostgreSQL
```

Production `GraphFactory` defaults to `RealRecordsRetrievalService`.
`MockRecordsRetrievalService` remains for isolated Protocol tests. No new
microservice, no public "retrieve records" HTTP API, no LLM/RAG/Qdrant/
Elasticsearch/MCP.

### 3. Authorization boundary

Identical to Phase 2, reused rather than reimplemented:

- **Doctor** — only encounters where `assigned_doctor_id == current_user.id`
- **Admin** — unrestricted, as before
- Unauthorized or unknown resources return **404** (`EncounterNotFoundError`),
  never a disclosing 403
- Authorization happens **before** associated rows are loaded, via
  `EncounterService.get_scoped_encounter()`
- Patient context is loaded from `encounter.patient_id` after that
  authorization — never via a standalone `GET /patients/{arbitrary_id}`
  path and never by trusting `patient_id` from graph/client state
- Query-level scoping on associated rows: intake is loaded
  `WHERE id = :intake_id AND encounter_id = :authorized_encounter_id`;
  documents and appointments are listed `WHERE encounter_id = :authorized_encounter_id`

`actor_id` is stored on `WorkflowState` at workflow start (the
process-scoped graph cannot close over a request-scoped `User`). The
retrieval service loads that actor and re-authorizes. Guessing a
`workflow_id` or planting another doctor's `patient_id` /
`encounter_id` in state cannot bypass the encounter assignment rule.

### 4. Records included (encounter-scoped only)

Confirmed Phase 4 decision: retrieval is **encounter-scoped**, not
patient-history-scoped. Doctor A never receives clinical content that
originated under Doctor B's encounter for the same patient.

| Record | What is returned | Ordering |
|--------|------------------|----------|
| Patient | Demographic fields: `id`, `first_name`, `last_name`, `date_of_birth`, `sex` | n/a (one row, via authorized encounter) |
| Encounter | `id`, `patient_id`, `assigned_doctor_id`, `status`, `reason`, `created_at` | n/a |
| Intake | The **workflow's** intake row (`id`, `encounter_id`, `structured_fields`, `validation_status`, `created_at`) | the `intake_id` captured at workflow start |
| Clinical documents | **Finalized** metadata only: `id`, `encounter_id`, `document_type`, `status`, `created_at` | `created_at DESC, id DESC` |
| Appointments | Rows with `encounter_id` equal to the authorized encounter: `id`, `encounter_id`, `scheduled_start`, `scheduled_end`, `status`, `reason` | `scheduled_start ASC, id ASC` |

Collections are capped at 100 items (`MAX_COLLECTION_SIZE`); overflowing
the cap is logged, not fabricated.

### 5. Records explicitly excluded

- Cross-encounter / other-doctors' clinical history for the same patient
- Draft, pending-review, and rejected clinical documents
- Clinical document **text** (`content`), `rejection_reason`, `version`,
  author/reviewer ids (confirmed: metadata-only in graph state)
- Appointments with `encounter_id IS NULL` (patient-level, not this visit)
- Patient contact details (`phone_number`, `email`, `address`)
- `created_by_id`, `updated_at`, password hashes, JWTs, audit internals
- Users table, idempotency keys, LangGraph checkpoint internals

### 6. Retrieval contract

`RecordsRetrievalService.retrieve(state) -> RecordsRetrievalResult` is
unchanged as a Protocol. `RecordsRetrievalResult` now carries:

```
mock, summary, source, retrieved_at
patient_context, encounter_context, intake_context
clinical_documents[], appointments[]
source_metadata[]   # {source_type, source_id, record_type}
```

The Phase 3 mock still implements this shape (`mock: True`, empty
contexts). Production sets `mock: False`, `source: "postgresql"`. Values
are plain strings / lists / dicts — never ORM instances, sessions, or
`dict[str, Any]` as the entire result.

### 7. Graph state / checkpoint implications

Intentionally checkpointed (needed by later nodes and HITL resume):

- IDs (`workflow_id`, `encounter_id`, `patient_id`, `intake_id`, `actor_id`)
- The minimized `records_context` above
- Still-mocked `knowledge_context` / `documentation_context`
- Orchestration bookkeeping (`current_stage`, interrupt decision)

**Not** checkpointed: document text, contact details, ORM objects,
sessions. A workflow can sit at Human Review for a long time; keeping
PHI in the checkpointer to the minimum required for the next node is
deliberate. Phase 6+ must re-fetch document content from PostgreSQL by
id if it needs the text.

### 8. Query strategy / N+1 prevention

Six bounded reads per retrieval after input validation:

1. Actor (`users` by `actor_id`)
2. Authorized encounter (`get_scoped_encounter` — admin by PK, doctor
   `WHERE id AND assigned_doctor_id`)
3. Patient demographics by `encounter.patient_id` (column-restricted SELECT)
4. Intake `WHERE id AND encounter_id`
5. Finalized document metadata `WHERE encounter_id AND status = finalized`
   (does **not** SELECT `content`)
6. Appointments `WHERE encounter_id`

No per-document or per-appointment query. Regression:
`test_retrieval_query_count_is_bounded_with_multiple_related_rows`.

`appointments.encounter_id` is a nullable FK without its own index in
the Phase 2 schema. No migration was added (not required for correctness
at current scale); a later index is a possible optimization, not a Phase
4 schema redesign.

### 9. Missing-record semantics

| Situation | Behavior |
|-----------|----------|
| Missing / unauthorized encounter | `EncounterNotFoundError` (404, non-disclosing) |
| Missing / malformed `actor_id` / ids in state | `InvalidWorkflowStateError` (400) |
| Authorized encounter whose patient row is gone | `PatientNotFoundError` (data integrity) |
| Missing intake, or intake not belonging to the authorized encounter | `IntakeRecordNotFoundError` |
| No finalized documents | empty list (not an error, not a mock document) |
| No encounter-scoped appointments | empty list |

Nothing is fabricated.

### 10. Audit behavior

Confirmed Phase 4 decision: **no** dedicated `records_retrieval.executed`
event. Retrieval is read-only and runs on every workflow start;
`workflow.started` already records actor, encounter, workflow id, and
timestamp. Per-access PHI-read audit is deferred (see Known limitations).
`AuditService` is not called from the retrieval path. No second audit
system.

### 11. Idempotency interaction

`POST /api/v1/workflows` still uses the Phase 2 `Idempotency-Key`
mechanism. A retry with the same key after Records Retrieval has already
run returns the original response and does **not** invoke the graph (or
the retrieval queries) a second time. Covered by
`test_idempotent_workflow_start_does_not_re_run_after_retrieval`.

### 12. Observability

Structured logs on success include `workflow_id`, `encounter_id`,
`stage=records_retrieval`, `outcome`, document/appointment **counts**,
and `duration_ms`. Complete patient records, document text, passwords,
and JWTs are not logged. Correlation IDs remain on the HTTP envelope;
`actor_id` / `workflow_id` are the in-graph trace keys (the compiled
graph cannot close over `request.state`).

### 13. Testing

| File | Covers |
|------|--------|
| `tests/test_records_retrieval_unit.py` | Result construction, minimization, serialization, mock/real key compatibility, invalid state |
| `tests/test_records_retrieval_integration.py` | PostgreSQL retrieval, finalized-only + metadata-only documents, empty collections, query-count/N+1, doctor/admin matrix, IDOR / cross-resource, workflow integration, idempotent start, concurrent reads |
| Existing Phase 3 workflow + durability tests | Updated to assert **real** `records_context` (`mock: False`) while knowledge/documentation stay mocked; checkpoint round-trip of the real payload |

### 14. Known limitations (Phase 4)

- Knowledge retrieval, documentation, and workflow action remain mocks.
- Encounter-scoped only — no patient-level cross-encounter history.
- Finalized documents only; drafts/pending/rejected are excluded.
- Document text is not carried in graph state.
- No dedicated per-retrieval PHI-access audit event (deferred; would
  belong to a later RBAC/audit-hardening phase).
- `appointments.encounter_id` is unindexed (Phase 2 schema unchanged).
- Collections capped at 100.

### 15. Explicit Phase 5+ exclusions

Phase 4 does **not** implement: LLMs, OpenAI/Anthropic/Gemini, prompt
engineering, embeddings, Qdrant, Elasticsearch, BM25, semantic search,
hybrid RAG, reranking, knowledge retrieval, clinical documentation
generation, MCP / MCP Gateway, external EHR/calendar/email, diagnosis or
treatment recommendations, new microservices, Redis, Kubernetes, or
cloud deployment.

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
│   │   │                   ClinicalDocument/Appointment/Audit/Idempotency/
│   │   │                   WorkflowOrchestration/RecordsRetrieval)
│   │   ├── orchestration/  LangGraph state, nodes, graph, runtime; Phase 4
│   │   │                   wires real Records Retrieval into the same graph
│   │   ├── repositories/   Persistence/query layer
│   │   ├── models/         SQLAlchemy ORM models + enums
│   │   ├── dependencies/   FastAPI DI (auth, RBAC, services, db session,
│   │   │                   graph runtime)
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
sequential duplicates).

Phase 3 test coverage (see the [Testing](#14-testing) subsection above for
details) adds: orchestration unit tests, full start/resume/reject workflow
integration tests with IDOR checks, a real **process-restart durability**
test, and a real **concurrent-resume race** test. Phase 4 adds real Records
Retrieval unit/integration/authorization/IDOR/workflow tests (see the
Phase 4 Testing subsection). The full suite — Phase 1 + Phase 2 + Phase 3
+ Phase 4 — passes together against one real disposable PostgreSQL
database (169 tests as of Phase 4).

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

See also [Known Phase 3 limitations](#15-known-phase-3-limitations-by-design)
and [Known limitations (Phase 4)](#14-known-limitations-phase-4)
above.

- No AI-assisted document drafting, summarization, or extraction — that is
  Phase 6/7+.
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
