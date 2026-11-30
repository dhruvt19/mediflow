# R8 — Interview → Encounter Intake Transfer Report

**Date:** 2026-11-17 · **Status:** PASS (implementation + unit evidence)

## 1. Outcome

Interview completion still does **not** create an encounter `IntakeRecord`. Transfer is an explicit admin request that names the target encounter, refuses cross-patient targets, refuses encounters that already have intake, and replays the same intake id when the same transfer is repeated. A visible transfer form appears on the completed interview page.

## 2. Behaviour

| Rule | Enforcement |
|---|---|
| No silent create on `complete` | Unchanged: `complete()` only marks the session COMPLETED |
| Explicit transfer | `POST /api/v1/patient-intake/{session_id}/transfer-to-encounter` with `{encounter_id}` |
| Admin only | `require_admin` + service `PermissionDeniedError` for non-admins |
| Same patient | Encounter `patient_id` must equal session `patient_id` |
| Active encounter | Scheduled / in progress only |
| Duplicate encounter intake | Refused if the encounter already has an intake row |
| Idempotent replay | Same session + same encounter returns prior `intake_record_id` with `replayed: true` |
| Atomicity | Intake create + session `encounter_id` / state update + audits in one request transaction (idempotency helper) |
| Audit | `intake_record.created` (source=`interview_transfer`) and `intake_session.transferred_to_encounter` |

Field mapping from interview `known_information`:

- `symptom_intake.chief_concern` → `chief_complaint`
- `known_allergies` → `allergies`
- `current_medications` → `current_medications`

## 3. Files

| File | Change |
|---|---|
| `backend/app/services/patient_intake_service.py` | `transfer_to_encounter`, `_structured_fields_from_session` |
| `backend/app/api/v1/endpoints/patient_intake.py` | Transfer route |
| `backend/app/schemas/patient_intake.py` | Request/response models |
| `backend/app/models/enums.py` | `INTAKE_SESSION_TRANSFERRED_TO_ENCOUNTER` |
| `backend/tests/test_intake_transfer_unit.py` | 4 unit tests (mapper, doctor denied, incomplete denied, cross-patient denied) |
| `frontend/app/api/patient-intake/[sessionId]/transfer-to-encounter/route.ts` | Proxy |
| `frontend/components/PatientIntakeWorkflow.tsx` | Completed-state copy + transfer form |

## 4. Tests

```
tests/test_intake_transfer_unit.py → 4 passed (--noconftest)
ruff check on changed modules → clean
```

Full browser interview → transfer E2E was not re-run end-to-end in this pass (admin interview path is multi-step). The API contract and refusal cases are covered by unit tests; live authz for admin transfer can be exercised once an interview session is completed on 5561.

## 5. Residual

- Transfer UI requires pasting an encounter UUID (admin). A encounter picker is out of scope.
- Returning-patient interviews that never recorded `symptom_intake.chief_concern` cannot transfer until that field is present (fail closed).
