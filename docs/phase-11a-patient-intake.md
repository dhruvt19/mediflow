# Phase 11A — Appointment & Patient Intake

Status: implemented.

Phase 11A turns an appointment/intake request into a structured, auditable
interview that answers one question:

> **Who is this patient, what do we already know, what are they reporting, and
> what is still missing?**

It is a **workflow preparation** capability, not a diagnostic system. Nothing
in this phase diagnoses, prescribes, recommends treatment, or invents clinical
facts.

---

## 1. Capabilities

| # | Capability | Implementation |
|---|---|---|
| 1 | Existing/new/ambiguous patient detection | `app/services/patient_matching_service.py` |
| 2 | Patient demographics | `PatientService` (reused) + intake step in `PatientIntakeService` |
| 3 | New-patient symptom intake | `SymptomIntake` / `SymptomReport` schemas + `PatientIntakeService.record_symptoms` |
| 4 | Progressive questioning | `app/services/intake_questioning.py` |
| 5 | Returning-patient history retrieval | `app/services/patient_history_service.py` |

They are composed as **one workflow** by
`app/services/patient_intake_service.py`, not shipped as five independent
features.

---

## 2. Workflow

### New patient

```text
Appointment / Intake
        ↓
Patient identification attempt            → status: needs_demographics
        ↓
Demographics collected                    → status: needs_symptoms
        ↓                                          (patient record created HERE)
Symptoms / reason for visit               → status: questioning
        ↓
Progressive questioning                   → status: ready_for_review
        ↓
Persist intake                            → status: completed
        ↓
Ready for clinician workflow
```

### Returning patient

```text
Appointment / Intake
        ↓
Patient identification (MATCHED)          → status: needs_symptoms
        ↓
Relevant documented history retrieved
        ↓
Demographics confirmation / correction    (allowed at any non-terminal step)
        ↓
Current reason for visit                  → status: questioning
        ↓
Progressive questioning (gaps only)       → status: ready_for_review
        ↓
Persist encounter/intake                  → status: completed
```

### Ambiguous

```text
Appointment / Intake
        ↓
Patient identification                    → status: ambiguous
        ↓
BLOCKED: a human must select a candidate, or register a new patient
        ↓
Continue safely with the explicit choice
```

`AMBIGUOUS` is never silently treated as `MATCHED`. This is enforced in code,
not by convention — `PatientIntakeService.start_session` raises
`AmbiguousPatientMatchError` (409) unless the caller supplies a
`resolved_patient_id` that is one of the reported candidates.

---

## 3. State machine

The interview is an **explicit persisted state machine**, stored per session in
`patient_intake_sessions.state` (JSONB). It never relies on conversational
memory.

```text
identifying ──► needs_demographics ──► needs_symptoms ──► questioning
                                                          │
                                                          ▼
                                              ready_for_review ──► completed

any non-terminal state ──► abandoned
```

The transition table lives in
`PatientIntakeService.ALLOWED_INTAKE_TRANSITIONS`, following the same convention
as `EncounterService._ALLOWED_TRANSITIONS`.

### Explicit state

```text
IntakeState
    session_id
    patient_id
    encounter_id
    flow                       (new_patient | returning_patient)
    known_information          what we have, and where it came from
    missing_information
    questions_asked
    answers                    verbatim
    current_question
    completion_status
    rejected_questions
```

**Architecture note (LangGraph).** The existing LangGraph graph
(`START → intake → records_retrieval → knowledge_retrieval → documentation →
human_review → workflow_action → END`) is a linear pipeline with a single
review interrupt. Patient intake is instead client-driven multi-turn
collection: each step is triggered by a distinct request from the
interviewer. Adding a second checkpointed graph would duplicate the
checkpoint lifecycle and state conventions for no benefit, so intake is a
persisted explicit state machine using the codebase's existing
transition-table pattern. No hidden global state is introduced.

---

## 4. Patient matching

`PatientMatchingService.identify` is deterministic — no LLM, no score.

| Result | Condition |
|---|---|
| `MATCHED` | Exactly one patient matches **both** a strong identifier (`phone_number` or `email`) **and** the demographic identity (`last_name` + `date_of_birth`) |
| `AMBIGUOUS` | More than one such patient, or the supplied identifiers match inconsistently across patients |
| `NEW` | No patient matched anything |

**Safety rule:** a single weak attribute can never identify a patient. Name
alone, or name plus date of birth, yields `AMBIGUOUS` or `NEW` — never
`MATCHED`. A dangerous false-positive identity match cannot occur by
construction.

The result exposes `matched_identifiers` / `mismatched_identifiers` so a human
resolves ambiguity from evidence. Internal scores are never exposed.

### Why there is no DB uniqueness constraint on identity

Deliberate (see `app/models/patient.py`):

- `last_name` / `phone_number` are **unnormalised free text**. A constraint on
  `(last_name, date_of_birth, phone_number)` would catch only byte-identical
  repeats while missing the formatting/case variants the matcher does catch
  (`"Smith"` vs `"smith"`, `"+1-555-0100"` vs `"(555) 555-0100"`).
- It would hard-block registration of a genuinely distinct person who shares a
  name, date of birth and household phone — surfacing a raw database error with
  no override path.

Duplicate-patient avoidance is enforced by the matcher
(`DuplicatePatientError`, an actionable 409) together with the existing
idempotency layer for retried requests.

---

## 5. Questioning engine

Two rules govern the LLM boundary:

1. **Deterministic rules decide.** Which question comes next, and whether the
   interview is complete, are pure functions of structured state
   (`QuestionPlanner`, `INTAKE_PLAN`). The LLM is never asked to decide those.
2. **The LLM interprets language, and only that.** It may word a question
   (`QuestionSelector._refine`) and may extract explicitly stated facts from a
   free-text answer (`LlmAnswerInterpreter`). Every proposal is validated by
   application code first.

### Question safety

`question_is_safe` rejects any wording that reads as a diagnosis
("This sounds like migraine.", "You probably have hypertension.") or a
treatment recommendation ("You should take aspirin."). A rejected or
unavailable proposal **falls back to the deterministic prompt** — the interview
never stalls because a model is down, and never invents a question.

### No inference

`SymptomReport` keeps `onset`, `duration`, `severity`, associated symptoms and
concerns as `None` unless the patient explicitly stated them. The extraction
schema (`IntakeAnswerExtraction`) is all-optional on purpose: an absent field
means *the patient did not state it*, never *the model may infer it*.

---

## 6. Provenance categories

These are never silently conflated:

| Category | Where it is held |
|---|---|
| Patient-provided information | `IntakeState.answers` (verbatim) and `known_information` |
| Existing-record information | `PatientHistory`, surfaced with its encounter/document provenance |
| Retrieved evidence | Document content in `PatientHistoryItem.documents` (finalized documents only) |
| LLM-generated clarification question | `IntakeQuestion.source = "llm_proposed"` |
| LLM-generated interpretation | `LlmAnswerInterpreter` output, validated against `IntakeAnswerExtraction` |

---

## 7. API

All routes are under `/api/v1/patient-intake`, RBAC `doctor | admin`, and every
session is scoped to the user who started it (admins may resume any). Mutations
run through `IdempotencyService`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/identify` | Identify a patient (`matched` / `new` / `ambiguous`) |
| `POST` | `/` | Start an intake session |
| `GET` | `/{sessionId}` | Current intake state |
| `POST` | `/{sessionId}/demographics` | Create (new) or correct (returning) demographics |
| `POST` | `/{sessionId}/symptoms` | Structured reason for visit |
| `POST` | `/{sessionId}/next-question` | Advance the interview |
| `POST` | `/{sessionId}/answers` | Record an answer |
| `GET` | `/{sessionId}/history` | Authorized, patient-scoped documented history |
| `POST` | `/{sessionId}/complete` | Complete the intake |

Errors are the project's standard `{ error_code, message, correlation_id }`.
Notable codes: `ambiguous_patient_match` (409), `duplicate_patient` (409),
`invalid_intake_state` (409), `demographics_required` (400),
`intake_session_not_found` (404), `patient_not_found` (404).

---

## 8. Database

One additive migration: `alembic/versions/b7c9e2d4a11a_patient_intake_sessions.py`

- New table `patient_intake_sessions` (`id`, `patient_id`, `encounter_id`,
  `status`, `state` JSONB, `created_by_id`, `correlation_id`, timestamps).
- Indexes on `patient_id`, `encounter_id`, `correlation_id`.
- CHECK constraint on `status`.
- **No change to `patients`, `encounters`, `intake_records` or any other
  existing table.** Existing data is preserved.

Clinical output of a completed interview is written through the existing
`Patient` / `IntakeRecord` models; `patient_intake_sessions` is workflow state,
not a second clinical record.

---

## 9. Security

Reviewed for: IDOR, missing authorization, patient enumeration, injection,
unsafe prompt construction, prompt injection, sensitive logging.

- **Authorization first.** `PatientHistoryService.get_history` authorizes
  before it reads: an admin may read any patient, a doctor only a patient with
  whom they have a **documented care relationship** — an assigned encounter
  (the established Phase 2 rule, unchanged) **or** a non-cancelled appointment
  with the patient. The appointment basis is what the appointment/intake
  workflow exists for: a doctor preparing to see a patient they have not
  previously seen. The frontend-supplied patient id is never trusted.
- **No patient enumeration.** An unauthorized doctor receives the same
  `patient_not_found` (404) as a nonexistent id.
- **No cross-patient retrieval.** History is scoped by `patient_id`, and the
  session's `patient_id` is set by the backend, not by the client.
- **Prompt injection.** Patient-supplied text is wrapped in a DATA block by
  `wrap_data_block`, and the system prompt states that the model extracts only
  explicitly stated facts. The model has **no** database or tool access and
  cannot mutate state.
- **LLM output validation.** All model output passes through
  `complete_structured` (Pydantic-validated, bounded retries). Malformed output
  is a typed error, never a silent default. Unsafe question wording is
  rejected by application code.
- **Sensitive logging.** Audit entries carry action + identifiers + counts, not
  PHI. Logs carry `session_id`, `flow`, `status` and counts — never patient
  names, answers or full records.

### Audit actions added

`patient.match_resolved`, `patient.history_accessed`, `intake_session.started`,
`intake_session.demographics_collected`, `intake_session.symptoms_collected`,
`intake_session.question_generated`, `intake_session.answer_recorded`,
`intake_session.completed`. Existing `patient.created` / `patient.updated` are
reused for record changes.

---

## 10. Frontend

New routes:

- `/dashboard/intake` — reason for visit + patient identification
- `/dashboard/intake/[sessionId]` — the interview

New components: `PatientIdentityPanel`, `IntakeStartForm`,
`PatientIntakeWorkflow`, `SymptomIntakeForm`, `ProgressiveQuestion`,
`PatientHistoryPanel`. `PatientForm` was extended additively with
`submitPath` / `submitLabel` / `onSaved` so the intake reuses the existing
demographics form instead of duplicating it.

UX covers: loading, empty state, validation errors, API errors, interrupted
session (state is persisted and resumable), ambiguous match (explicit
selection), no historical records (explicit empty state), incomplete intake,
and successful completion. The progress list never implies clinical certainty.

---

## 11. Configuration

No new environment variables. The intake reuses the existing LLM
configuration; when the provider is unconfigured the workflow degrades to
deterministic questioning rather than failing.

---

## 12. Testing

- `tests/test_patient_matching.py` — exact match, no match, ambiguous,
  incomplete identifier, conflicting identifiers, partial demographic match,
  email normalisation.
- `tests/test_intake_questioning.py` — question generation, answer processing,
  state progression, completion, repeated-question prevention, insufficient
  information, question safety (accepted/rejected wording), LLM failure
  fallback, unsafe-wording fallback.
- `tests/test_patient_history.py` — existing history with provenance, no
  history, drafts excluded, scoped access, unauthorized access, unknown
  patient.
- `tests/test_patient_intake.py` — new-patient workflow end to end,
  returning-patient workflow end to end, ambiguous blocking + human resolution,
  LLM-unavailable safe fallback.

---

## 13. Known limitations

- The interview state machine is persisted but sessions are not yet linked to
  an `Encounter` row at completion (`patient_intake_sessions.encounter_id` is
  nullable and currently unused). Creating the encounter is the next
  clinician-workflow step, not part of intake.
- `PatientHistoryService` returns prior encounter reasons and finalized
  document text verbatim. It performs no summarization or extraction of
  medications/allergies/diagnoses from free text; the `medications`,
  `allergies`, `documented_diagnoses` and `investigations` fields are populated
  only from explicitly structured `IntakeRecord.structured_fields` keys.
- Question wording may be LLM-refined; the question *sequence* is always
  deterministic. There is no adaptive branching on answer content.
- History is **bounded** (encounters + documents per encounter) and reports its
  bounds and truncation, but is still a single page — there is no cursor/offset
  paging for very large histories.
- `HistoricalFact.document_id` is always `None` today: facts are derived from
  structured `IntakeRecord` fields only. The field exists so 11B can attach
  document-derived facts without changing the contract. No fact is extracted
  from free text.
- Facts recorded at the same instant are all `current`; nothing orders them
  more finely.
- Frontend has no unit-test framework in this repository (only
  `type-check`/`lint`/`build`), so UI behaviour is covered by typed exhaustive
  mappings and backend/API contract tests rather than component tests.

---

## 14. Production hardening (Phase 11A remediation)

The implementation was audited and re-hardened. These are the properties that
are now guaranteed, and how.

### Transaction boundary

`PatientIntakeService` never commits. The commit is owned by
`IdempotencyService.run` at the API layer, so the idempotency placeholder, the
domain mutation and the audit events commit — or roll back — as one atomic
unit. **Every** intake mutation routes through that boundary, including
`/symptoms`, `/next-question`, `/answers` and `/decline`. Previously those
four bypassed it and their writes were discarded by `Session.close()`.

`tests/test_patient_intake_persistence.py` proves this with a `get_db`
override that opens a brand-new session per request (the real production
shape) and then reads the result back from a third, independent session.

### Idempotency

Two layers:

1. `IdempotencyService` replays the stored response for a repeated
   `Idempotency-Key`.
2. Natural idempotency in the service, for retries that arrive without a key:
   - `next_question` returns the *outstanding* question rather than issuing a
     new one, so a retry can never burn a question and skip to the next.
   - `submit_answer` / `decline_question` are first-write-wins no-ops when the
     question is already recorded.
   - `complete` and `abandon` return the terminal view instead of failing.

### Optimistic concurrency

`patient_intake_sessions.version` mirrors `clinical_documents.version`. Every
state change is written as
`UPDATE ... WHERE id = :id AND version = :expected` and the version is
incremented in the same statement. A losing writer gets
`concurrent_modification` (409) — never a silent overwrite.

### Patient-registration concurrency

`PatientIntakeService.register_patient` takes a PostgreSQL **transaction-scoped
advisory lock** (`pg_advisory_xact_lock`) on the canonical identity key *before*
the duplicate check, serializing the check-then-act window. Two concurrent
registrations of the same person produce **one** patient row; the second
resolves to the patient the first created (`origin="reused"`). The key is
derived by `app.core.identity_normalization.canonical_identity_key`.

There is deliberately still no `UNIQUE` constraint on `patients` — see §4.

### One authoritative transition policy

`ALLOWED_INTAKE_TRANSITIONS` is the single enforcement point: every
state-changing operation goes through `PatientIntakeService._write_state`,
which validates the target against the table and applies the version guard
together. There is no second rule set.

```text
IDENTIFYING        → {IDENTIFYING, NEEDS_DEMOGRAPHICS, NEEDS_SYMPTOMS, ABANDONED}
NEEDS_DEMOGRAPHICS → {NEEDS_DEMOGRAPHICS, NEEDS_SYMPTOMS, ABANDONED}
NEEDS_SYMPTOMS     → {NEEDS_SYMPTOMS, QUESTIONING, ABANDONED}
QUESTIONING        → {QUESTIONING, READY_FOR_REVIEW, ABANDONED}
READY_FOR_REVIEW   → {READY_FOR_REVIEW, COMPLETED, ABANDONED}
COMPLETED          → {}
ABANDONED          → {}
```

Self-transitions are permitted so a later step can *correct* earlier data
without moving the workflow backwards. Terminal states accept nothing.

### Skip / resume semantics

Declining a question is an explicit, recorded decision
(`IntakeDecline` with `reason: "skipped" | "unavailable"`), never a side
effect. The interview stays in `QUESTIONING` while required information is
missing, and `IntakeState.missing_information` reports exactly which fields
are still required. Skipped **required** questions are re-offered once the rest
of the plan is exhausted, so there is always a recovery path. `complete()`
refuses an intake whose required fields are absent — incomplete information is
never represented as completed. Closing an intake early requires the explicit
`POST /{sessionId}/abandon`.

### LLM state allowlist

Application code owns workflow state. `LlmAnswerInterpreter` drops any
`additional_stated_facts` key that is not an `INTAKE_PLAN` field, and
`PatientIntakeService._authoritative_only` enforces the same filter again at
the merge point. A model cannot write `status`, `patient_id`, `demographics`,
`symptom_intake`, `chief_concern` or `completion_status`, whatever it returns.
`tests/test_patient_intake_security.py` exercises this with an adversarial
payload and with a deliberately hostile interpreter.

### Identity normalization

`app.core.identity_normalization` is the single policy shared by the SQL
candidate lookup and the Python comparison. Previously the SQL phone expression
stripped only `-`, ` ` and `.` while Python stripped every non-digit, so a
`+`-prefixed number could not be found by a probe of the same number.
`tests/test_identity_normalization.py` asserts the two agree over a matrix of
equivalent spellings (country code, leading `+`, spaces, hyphens, parentheses,
dots).

### Returning-patient history in the UI

The four states are distinct and never conflated: **loading**, **available with
history**, **available with no history** (`has_history = false` from the
backend), and **unavailable/error**. The frontend never synthesizes a
`PatientHistory`, so a failed fetch can never be rendered as "the patient has
no history".

### Frontend progress

`lib/intake-steps.ts` holds an explicit, exhaustive
`Record<IntakeSessionStatus, IntakeStep>` mapping. TypeScript rejects the build
if a status is added without a step.

---

## 15. Closure fixes

### Initial transition is validated like any other

`start_session` validates `IDENTIFYING -> NEEDS_DEMOGRAPHICS` (or
`NEEDS_SYMPTOMS`) through `_require_transition` **before** creating the row.
`ALLOWED_INTAKE_TRANSITIONS` is now the single transition mechanism for
creation and mutation alike.

`_require_operation_allowed` is a separate *operation precondition* (which
actions make sense in a state) and is deliberately not a transition check.

### Registration is serialized and duplicate-guarded on both endpoints

`PatientRepository.acquire_identity_lock` takes a transaction-scoped
`pg_advisory_xact_lock` on the canonical identity key, and is called by both
`PatientIntakeService.register_patient` and
`PatientService.create_patient`. Concurrent registration of the same person
through **either** endpoint produces one patient row.

A duplicate is a **confirmed** duplicate only (`PatientMatchingService.
find_confirmed_duplicates`): a strong identifier *and* the demographic identity
both agreeing. A relative sharing a household phone is not a duplicate and is
never blocked.

Policy difference: intake **resolves** to the existing patient; the
administrative patients API **refuses** with `duplicate_patient` (409), because
it is an explicit creation action.

### Identity lock key excludes email

`canonical_identity_key` is exactly `last_name + date_of_birth + phone_number`.
Email is not part of it: including it would let one person registered under two
spellings of their address derive two lock keys and escape serialization.

### Bounded history

`PatientHistoryService.get_history` is bounded and reports its bounds:

| Bound | Value |
| --- | --- |
| `encounter_limit` | caller-supplied, clamped to `MAX_ENCOUNTER_LIMIT` (50), default 20 |
| `document_limit_per_encounter` | 5 |
| `created_from` / `created_to` | optional window on the encounter |

`encounters_truncated` and `PatientHistoryItem.documents_truncated` make
truncation visible; nothing is silently dropped.

### Historical facts

`HistoricalFact` replaces the flat string aggregates for `medications`,
`allergies`, `investigations` and `documented_diagnoses`. Each carries `value`,
`field`, `recorded_at`, `encounter_id`, `intake_id`, `document_id`,
`source_kind` and `status`.

`recorded_at` is `None` when the source records no date — it is never invented.
Ranking is conservative: if any fact for a field is undated the whole group is
`unknown`; otherwise the newest recording is `current` and the rest
`superseded`. Facts recorded at the *same* instant are all `current`, because
nothing finer is available to order them.

### History demographics policy

`PatientHistory.demographics` is `PatientDemographicsSummary`
(`first_name`, `last_name`, `date_of_birth`, `sex`) — exactly the Phase 4
`PatientDemographicRow` projection. Contact details (`phone_number`, `email`,
`address`) stay in the database.

### Correlation id

`start_session` stores the request-scoped id produced by the existing
`correlation_id_middleware` in `patient_intake_sessions.correlation_id`. No new
tracing system is introduced.

### Plan/protected key invariant

`PLAN_FIELDS` and `_PROTECTED_STATE_KEYS` are asserted disjoint at import time;
the allowlist filter no longer carries a redundant, unreachable second check.
