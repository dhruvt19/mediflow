# End-to-end system workflows

These workflows reconstruct source execution paths; they are not fresh browser recordings. Each sequence source under `diagrams/sequence_*.mmd` maps the user objective to frontend, API, service and persistence steps. LLM/external calls are present only in the relevant generation/retrieval workflow; operational CRUD does not automatically invoke AI.


## 1. Login and session

**Objective / entry:** Login page.

**Execution:** Browser -> Next login proxy -> backend auth service -> users table -> signed token -> HttpOnly cookie -> users/me on subsequent server requests.

**API family:** `/api/v1/auth/login` (exact operations in section 11).

**Service evidence:** `backend/app/services/auth_service.py:1`.

**Error and fallback scenarios:** Wrong password, inactive account and malformed/expired token are denied; frontend transport errors remain distinct.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_01.mmd`.

## 2. Patient and encounter registration

**Objective / entry:** Patients/new and encounters/new.

**Execution:** Admin submits patient -> service validates/persists/audits -> admin creates encounter with patient and assigned doctor -> scoped detail page loads.

**API family:** `/api/v1/patients` (exact operations in section 11).

**Service evidence:** `backend/app/services/patient_service.py:1`.

**Error and fallback scenarios:** Invalid parent references, denied role and idempotency mismatch are rejected.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_02.mmd`.

## 3. Progressive intake and transfer

**Objective / entry:** Dashboard intake.

**Execution:** Resolve identity -> start session -> capture demographics and symptoms -> ask/answer/decline bounded questions -> retrieve history -> complete -> explicit transfer into encounter intake.

**API family:** `/api/v1/patient-intake` (exact operations in section 11).

**Service evidence:** `backend/app/services/patient_intake_service.py:1`.

**Error and fallback scenarios:** Ambiguous identity, stale version, invalid transition, unsafe/unsupported interpreted facts and incomplete required data stop progression.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_03.mmd`.

## 4. Grounded AI draft and human review

**Objective / entry:** Encounter workflow panel.

**Execution:** Start workflow -> authorize encounter/intake -> checkpoint intake/records -> LLM query -> hybrid knowledge -> LLM draft -> local grounding -> checkpoint review interrupt -> doctor inspect/edit/approve/reject.

**API family:** `/api/v1/workflows` (exact operations in section 11).

**Service evidence:** `backend/app/services/workflow_orchestration_service.py:1`.

**Error and fallback scenarios:** Provider or search failure surfaces typed failure; rejected review terminates; approval saves an accepted draft but is not document finalization.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_04.mmd`.

## 5. Bounded regeneration

**Objective / entry:** Human-review panel.

**Execution:** Doctor submits feedback -> service checks remaining attempts and revision identity -> build revision prompt with prior draft and authorized evidence -> schema validation/grounding -> save revision -> return to review.

**API family:** `/api/v1/workflows` (exact operations in section 11).

**Service evidence:** `backend/app/services/document_revision_service.py:1`.

**Error and fallback scenarios:** Feedback cannot create patient evidence; default two regenerations; concurrent/stale review attempts fail.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_05.mmd`.

## 6. Manual document finalization

**Objective / entry:** Document detail/review queue.

**Execution:** Author draft -> optional content edit -> submit -> assigned doctor finalizes or rejects -> if rejected reopen to draft -> audit each transition.

**API family:** `/api/v1/clinical-documents` (exact operations in section 11).

**Service evidence:** `backend/app/services/clinical_document_service.py:1`.

**Error and fallback scenarios:** Finalized is terminal; rejection reason and expected-version rules apply; clinical finalization is separate from graph acceptance.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_06.mmd`.

## 7. Explicit follow-up action

**Objective / entry:** Approved workflow action panel.

**Execution:** Doctor submits typed action parameters -> gate checks checkpoint approval and persisted document -> canonical logical key/advisory lock -> reuse or dispatch handler -> create local appointment/task/draft -> commit execution plus audit.

**API family:** `/api/v1/workflows` (exact operations in section 11).

**Service evidence:** `backend/app/services/workflow_action_service.py:1`.

**Error and fallback scenarios:** Overlap may create failed execution response; HTTP 200 does not imply action success; no external delivery.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_07.mmd`.

## 8. Pre-visit summary and proposal review

**Objective / entry:** Intake/patient context panels.

**Execution:** Read bounded history -> normalize facts/conflicts/gaps -> generate validated summary/proposal -> verify provenance/safety -> persist -> doctor records versioned proposal decision.

**API family:** `/api/v1/pre-visit-summaries` (exact operations in section 11).

**Service evidence:** `backend/app/services/pre_visit_summary_service.py:1`.

**Error and fallback scenarios:** Missing evidence stays disclosed; a decision changes proposal records only.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_08.mmd`.

## 9. File upload and download

**Objective / entry:** Patient files page.

**Execution:** Authorize patient -> receive multipart stream -> enforce byte limit/type metadata -> write temporary blob/hash -> atomic final object -> relational metadata/audit -> scoped download.

**API family:** `/api/v1/patients` (exact operations in section 11).

**Service evidence:** `backend/app/services/patient_file_service.py:1`.

**Error and fallback scenarios:** Oversize, path traversal and storage failure are handled; content is not parsed; DB/blob failure is a separate recovery boundary.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_09.mmd`.

## 10. Invoice and payment

**Objective / entry:** Patient billing pages.

**Execution:** Create draft lines -> compute integer totals -> issue -> row-lock invoice for payment -> check remaining balance -> append payment -> update cached paid amount and audit.

**API family:** `/api/v1/invoices` (exact operations in section 11).

**Service evidence:** `backend/app/services/billing_service.py:1`.

**Error and fallback scenarios:** Overpayment, invalid currency/amount/state and stale operations fail; no payment gateway is contacted.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_10.mmd`.

## 11. Medication/counselling recording

**Objective / entry:** Patient history extension pages.

**Execution:** Scope patient -> validate optional encounter/date/follow-up links -> preserve author-stated observations -> insert/update allowed record -> audit -> render history.

**API family:** `/api/v1/medication-records` (exact operations in section 11).

**Service evidence:** `backend/app/services/medication_record_service.py:1`.

**Error and fallback scenarios:** No diagnosis, prescription or inferred comprehension is produced.

**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.

**Sequence diagram:** `diagrams/sequence_11.mmd`.
