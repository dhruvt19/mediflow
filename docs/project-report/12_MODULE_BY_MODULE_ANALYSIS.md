# Module-by-module implementation analysis

Each module below distinguishes source implementation from fresh execution. The passing offline selection provides evidence for isolated logic, not blanket proof of every connected path. Major classes/methods are extracted from source and referenced with line numbers. Database operations and API contracts should be read together with sections 10 and 11.


## Identity and sessions

**Purpose / problem solved:** Login/register and active-account validation.

**Input:** Email/password or bearer token.

**Chronological processing:** Password hash verification -> JWT issue/validation -> current database user.

**Output:** Token or public user.

**Dependencies and database interactions:** UserRepository; security/jwt.py; security/password.py.

**Source:** `backend/app/services/auth_service.py:28` (AuthService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Invalid credentials and inactive/invalid-token errors; no verified SSO/MFA.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Registration, login, and token-issuance use cases.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| register_user | 35 | Public self-service registration permits only the doctor role. |
| provision_admin | 41 | Operator-only use case, exposed solely through the local provisioning CLI. |
| authenticate | 64 | Validate credentials and return the authenticated user. |
| issue_access_token | 87 |  |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Patient records and matching

**Purpose / problem solved:** Create/update scoped patient demographics.

**Input:** Patient DTOs, search, UUID.

**Chronological processing:** Role admission -> normalized identifiers -> service/reference validation -> repository/audit.

**Output:** PatientPublic or paginated records.

**Dependencies and database interactions:** PatientRepository; patient_matching_service.py; patient_access.py.

**Source:** `backend/app/services/patient_service.py:29` (PatientService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Possible/ambiguous identity matches need explicit resolution; no probabilistic clinical identity guarantee.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for creating, retrieving, updating, and listing patients.  NOTE ON TRANSACTION BOUNDARIES: mutating methods deliberately do NOT call ``session.commit()`` themselves. The commit is owned by the caller's outer boundary (the API layer, via ``IdempotencyService.run``) so that the idempotency-key placeholder, the domain mutation, and the audit event all commit — or roll back — as a single atomic unit (Phase 2 spec Sections 15 and 18).

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| create_patient | 47 | Register a patient, serialized against concurrent registration. |
| get_patient | 97 | self._encounters.exists_assigned_encounter, self._patients.get_by_id |
| update_patient | 112 | self._audit.record, self._patients.get_by_id, self._patients.update |
| list_patients | 138 | self._patients.list_paginated |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Encounters

**Purpose / problem solved:** Manage assigned patient visits.

**Input:** Patient/doctor references, reason, status.

**Chronological processing:** Authorize -> validate cross-entity references -> enforce transition -> persist/audit.

**Output:** Encounter and scoped workflow link.

**Dependencies and database interactions:** EncounterRepository; ReferenceValidator.

**Source:** `backend/app/services/encounter_service.py:48` (EncounterService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Completed/cancelled terminal states; stale or unauthorized context is denied.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for creating, retrieving, and transitioning encounters.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call ``session.commit()`` themselves — see ``PatientService`` docstring for why (Phase 2 spec Sections 15 and 18).

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| create_encounter | 63 | self._audit.record, self._encounters.create, self._patients.get_by_id, self._users.get_by_id |
| get_scoped_encounter | 89 | Fetch an encounter, enforcing doctor-assignment scoping. |
| transition_status | 106 | self._audit.record, self._encounters.update_status, self.get_scoped_encounter |
| list_encounters | 128 | self._encounters.list_paginated |
| list_patient_encounters | 149 | List one patient's encounters under the existing role scope. |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Manual intake

**Purpose / problem solved:** Store structured encounter intake and completeness.

**Input:** Encounter UUID, structured intake fields.

**Chronological processing:** Scope encounter -> compute missing mandatory fields -> persist validation status.

**Output:** Intake record with complete/incomplete state.

**Dependencies and database interactions:** IntakeRecordRepository.

**Source:** `backend/app/services/intake_service.py:36` (IntakeService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Does not diagnose; incomplete input must not become fabricated evidence.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for creating, retrieving, and updating intake records.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call ``session.commit()`` themselves — see ``PatientService`` docstring for why (Phase 2 spec Sections 15 and 18).

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| create_intake_record | 50 | self._audit.record, self._encounters.get_scoped_encounter, self._intake_records.create |
| get_intake_record | 82 | self._encounters.get_scoped_encounter, self._intake_records.get_by_id |
| update_intake_record | 91 | self._audit.record, self._encounters.get_scoped_encounter, self._intake_records.get_by_id, self._intake_records.update |
| list_intake_records | 124 | self._encounters.get_scoped_encounter, self._intake_records.list_for_encounter |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Progressive patient intake

**Purpose / problem solved:** Resumable identity/demographic/symptom interview.

**Input:** Session UUID, expected version, answers and explicit choices.

**Chronological processing:** Identify -> demographics -> symptoms -> bounded question selection/interpretation -> completeness -> complete/transfer.

**Output:** Persisted session state and encounter intake.

**Dependencies and database interactions:** PatientIntakeSessionRepository; intake_questioning.py; patient_history_service.py.

**Source:** `backend/app/services/patient_intake_service.py:181` (PatientIntakeService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Optimistic version guards and allowed operations; typed text is not voice capture.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for the appointment/patient-intake workflow.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call ``session.commit()`` themselves. The commit is owned by the caller's outer boundary (the API layer, via ``IdempotencyService.run``) so the idempotency placeholder, the intake mutation, the created patient and the audit events commit or roll back as one atomic unit.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| identify | 212 | self._audit.record, self._matching.identify |
| start_session | 233 | Open an intake interview and move it to its first actionable state. |
| register_patient | 333 | Create the patient for ``demographics``, or resolve to an existing one. |
| collect_demographics | 395 | Create the patient record, or correct an existing one. |
| record_symptoms | 467 | self._audit.record, self._get_scoped_session, self._view, self._write_state |
| next_question | 494 | Return the question currently awaiting an answer, or issue the next one. |
| submit_answer | 544 | self._audit.record, self._authoritative_only, self._authoritative_only(extracted).items, self._get_scoped_session, self._interpreter.interpret, self._require_operation_allowed, self._view, self._write_state |
| decline_question | 586 | Record that a question was explicitly not answered. |
| get_history | 644 | self._audit.record, self._get_scoped_session, self._history.get_history |
| complete | 674 | self._audit.record, self._get_scoped_session, self._planner.is_complete, self._require_operation_allowed, self._view, self._write_state |
| transfer_to_encounter | 711 | Create an encounter IntakeRecord from a completed interview. |
| abandon | 850 | Explicitly close an interview. Never an accidental side effect. |
| get_state | 875 | self._get_scoped_session, self._view |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Clinical document lifecycle

**Purpose / problem solved:** Author/edit/submit/reject/finalize clinical records.

**Input:** Document DTOs, expected version, decision reason.

**Chronological processing:** Scope encounter -> state/version checks -> update document -> audit.

**Output:** ClinicalDocumentPublic.

**Dependencies and database interactions:** ClinicalDocumentRepository.

**Source:** `backend/app/services/clinical_document_service.py:59` (ClinicalDocumentService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Drafted -> pending_review -> finalized/rejected; rejected can reopen; finalized is terminal.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for authoring, reviewing, and finalizing/rejecting clinical documents.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call ``session.commit()`` themselves — see ``PatientService`` docstring for why (Phase 2 spec Sections 15 and 18).

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_encounter | 76 | Check current encounter assignment without testing mutation state. |
| create_document | 80 | self._audit.record, self._documents.create, self._encounters.get_scoped_encounter |
| get_document | 113 | self._documents.get_by_id, self._encounters.get_scoped_encounter |
| get_document_for_encounter | 123 | Authorize ``encounter_id`` first, then load a document only inside it. |
| list_for_encounter | 140 | self._documents.list_for_encounter, self._encounters.get_scoped_encounter |
| list_scoped | 146 | Cross-encounter document list (e.g. the pending-review queue). |
| update_content | 170 | self._audit.record, self._documents.update_content, self._session.refresh, self.get_document |
| submit_for_review | 199 | self._transition |
| finalize | 209 | self._transition |
| reject | 220 | self._transition |
| reopen | 240 | rejected -> drafted. Confirmed unlimited, no cap (Section 10). |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Appointments

**Purpose / problem solved:** Create/list and transition local appointments.

**Input:** Patient, doctor, start/end, optional encounter.

**Chronological processing:** Authorize -> reference/time validation -> overlap check -> DB exclusion constraint -> audit.

**Output:** AppointmentPublic.

**Dependencies and database interactions:** AppointmentRepository.

**Source:** `backend/app/services/appointment_service.py:49` (AppointmentService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** No external calendar delivery; timezone/overlap/transaction failures remain typed.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for creating, retrieving, and cancelling appointments.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call ``session.commit()`` themselves. An overlap lost to the exclusion constraint rolls back only the appointment INSERT (a savepoint), so a caller can still record its own outcome in the same transaction. See ``PatientService`` for why services do not commit (Phase 2 spec Sections 15 and 18).

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| create_appointment | 67 | self._create_appointment, self._session.rollback |
| get_appointment | 141 | self._appointments.get_by_id |
| transition_status | 152 | self._appointments.update_status, self._audit.record, self.get_appointment |
| list_appointments | 179 | self._appointments.list_paginated |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Records retrieval

**Purpose / problem solved:** Assemble authorized structured context for workflow.

**Input:** Workflow state, patient/encounter/intake identifiers.

**Chronological processing:** Validate linked identities -> bounded relational reads -> construct source metadata.

**Output:** Patient/intake/encounter/document/appointment context.

**Dependencies and database interactions:** SQLAlchemy repositories and graph session.

**Source:** `backend/app/services/records_retrieval_service.py:71` (RealRecordsRetrievalService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Read-only business access; privacy must precede retrieval; opaque files are not extracted facts.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Authorize against the assigned encounter, then load associated rows.  Session handling matches ``intake_node``: the compiled graph is process-scoped and cannot close over a request-scoped ``Session``, so each ``retrieve()`` opens a short-lived sync session via ``SessionLocal`` (looked up at call time so tests can monkeypatch it) unless a factory is injected for isolated tests.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| retrieve | 85 | self._open_session, self._retrieve_authorized, session.close |
| load_authorized_snapshot | 171 | Authorize the encounter, then load the same bounded collections |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Knowledge retrieval

**Purpose / problem solved:** Retrieve controlled knowledge passages.

**Input:** Normalized query, filters, top-K and strategy.

**Chronological processing:** Application limits -> hybrid retriever -> metadata-rich passages.

**Output:** RetrievalResult with evidence flag.

**Dependencies and database interactions:** RagRuntime; Qdrant/Elasticsearch; local models.

**Source:** `backend/app/services/knowledge_retrieval_service.py:16` (KnowledgeRetrievalApplicationService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Both hybrid backends required; relevance of nonempty hits still needs evaluation.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| retrieve | 20 | self._runtime.retrieve |
| health | 37 | self._runtime.health |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## AI drafting and revision

**Purpose / problem solved:** Transform authorized context to grounded draft.

**Input:** Records, knowledge, prior draft and reviewer instructions.

**Chronological processing:** Build versioned prompt/schema -> LLM -> parse/validate -> ground -> attach metadata.

**Output:** DocumentationResult; no direct DB write.

**Dependencies and database interactions:** complete_structured; llm/grounding.py.

**Source:** `backend/app/services/documentation_agent.py:68` (DocumentationAgent).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Bounded attempts; feedback is not clinical evidence; generation-only authority.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| generate | 72 |  |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Durable workflow and review

**Purpose / problem solved:** Start/read/resume/regenerate a clinical workflow.

**Input:** Encounter/intake identity, review decision and versioned context.

**Chronological processing:** Authorize -> lock/checkpoint -> run graph -> interrupt -> save accepted revision/document -> resume/reconcile.

**Output:** Workflow public projection and revisions.

**Dependencies and database interactions:** GraphRuntime; DocumentRevisionService; clinical document service.

**Source:** `backend/app/services/workflow_orchestration_service.py:105` (WorkflowOrchestrationService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Checkpoint/ORM transactions are separate; graph action node remains mock.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for starting, inspecting, and resuming Phase 3 workflows.  NOTE ON TRANSACTION BOUNDARIES: ``start_workflow`` and ``resume_workflow`` (including regeneration) never call ``session.commit()``. Their caller owns the request transaction - over HTTP that is ``IdempotencyService.run``, which commits the domain rows, audit events and stored replay response together, and which also releases the transaction-scoped advisory lock at that commit. A direct caller must commit (or roll back) the session itself.  One write is deliberately outside the request transaction: the audit event for a refused regeneration (limit reached) is committed in its own short transaction, because the refusal must stay audited while the request transaction - including any idempotency reservation - rolls back with the error.  The read paths (``get_workflow``, ``list_revisions``) commit their own compensating writes; they are not idempotent mutations.  Graph nodes read this session. Checkpoints stay on the process pool so a later process can read them after commit. A start that raises deletes that new thread first, so a rolled-back request does not leave one. Startup alone owns the library's schema setup; binding a request performs no DDL.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_encounter | 154 | Check current encounter assignment without testing mutation state. |
| start_workflow | 158 | Checkpoint the origin request trace alongside the workflow identity. |
| get_workflow | 249 | self._acquire_workflow_lock, self._build_public, self._encounters.get_scoped_encounter, self._needs_compensating_persist, self._needs_compensating_revision, self._persist_approved_draft, self._persist_revision_from_snapshot, self._safe_get_state, self._session.commit |
| get_workflow_for_encounter | 277 | Read the workflow belonging to an encounter (one per encounter). |
| authorize_resume | 294 | Authorize a replay without recovery writes or a state transition. |
| resume_workflow | 310 | self._acquire_workflow_lock, self._audit.record, self._build_public, self._encounters.get_scoped_encounter, self._is_waiting_for_review, self._persist_approved_draft, self._record_terminal_audit_event, self._regenerate_draft, self._revisions.latest_for_workflow, self._runtime.resume, self._safe_get_state |
| list_revisions | 416 | self._acquire_workflow_lock, self._encounters.get_scoped_encounter, self._needs_compensating_revision, self._persist_revision_from_snapshot, self._revisions.list_for_workflow, self._safe_get_state, self._session.commit |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Explicit workflow actions

**Purpose / problem solved:** Create deliberate local follow-up artifacts after approval.

**Input:** Workflow UUID, action type and typed parameters.

**Chronological processing:** Approval/ownership gate -> canonical logical key -> advisory lock -> existing result/retry -> handler -> audit.

**Output:** Execution record linked to local resource.

**Dependencies and database interactions:** ActionDispatcher; appointments; tasks; communication drafts.

**Source:** `backend/app/services/workflow_action_service.py:104` (WorkflowActionService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** No external messaging; successful action not repeated; failed execution can be HTTP 200 body.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_execution | 123 | Use the existing approval/ownership gate before HTTP cache replay. |
| execute | 128 | self._audit_workflow, self._claim, self._dispatcher.dispatch, self._gate.authorize_execution, self._linked_outcome, self._lock, self._mark_failed, self._mark_succeeded, self._record_duplicate, self._session.rollback |
| list_executions | 216 | self._executions.list_for_workflow, self._gate.authorize_read |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Pre-visit summaries

**Purpose / problem solved:** Summarize bounded history and disclose conflicts/gaps.

**Input:** Authorized patient/session history and summary request.

**Chronological processing:** Care relationship -> history normalization -> conflicts/gaps -> bounded model -> claim validation -> save.

**Output:** PreVisitSummaryPublic.

**Dependencies and database interactions:** PatientHistoryService; PreVisitSummaryGenerator.

**Source:** `backend/app/services/pre_visit_summary_service.py:77` (PreVisitSummaryService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** History truncation is explicit; unverified facts cannot become established history.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for pre-visit clinical context and summaries.  NOTE ON TRANSACTION BOUNDARIES: mutating methods do not ``commit()``. The commit is owned by the caller's outer boundary (``IdempotencyService.run``), so the idempotency placeholder, the summary row and the audit events commit - or roll back - as one atomic unit. A failed generation can therefore never leave a partial row.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_patient | 87 | Check patient visibility without generating, mutating, or auditing. |
| generate | 114 | Build and persist one pre-visit summary. |
| get_summary | 262 | self._access.may_read, self._audit.record, self._summaries.get_by_id, self._to_view |
| list_summaries | 278 | self._access.may_read, self._summaries.list_for_patient, self._to_view |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Clinical proposals

**Purpose / problem solved:** Generate grounded review-only proposals.

**Input:** Patient/session evidence and proposal type.

**Chronological processing:** Authorize -> bounded evidence -> LLM batch -> safety/grounding -> persist proposals.

**Output:** Proposal list/status.

**Dependencies and database interactions:** ClinicalProposalGenerator; ProposalSafetyValidator; ProposalGrounder.

**Source:** `backend/app/services/clinical_proposal_service.py:79` (ClinicalProposalService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Not diagnosis/prescribing; supported proposal kinds constrained by schema.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Generates, validates, grounds and persists clinical workflow proposals.  NOTE ON TRANSACTION BOUNDARIES: this service does not ``commit()``. The commit is owned by the caller's outer boundary (``IdempotencyService.run`` in 11C-6), so the proposals and their audit events commit - or roll back - as one atomic unit. A failed generation can therefore never leave a partial batch behind.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_patient | 89 | Check patient visibility without generating, mutating, or auditing. |
| generate_proposals | 118 | Generate and persist proposals for one patient. |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Proposal decisions

**Purpose / problem solved:** Record clinician accept/reject/modify decisions.

**Input:** Proposal UUID, expected version, decision/reason/modification.

**Chronological processing:** Lookup -> ownership -> safety/transition/version validation -> append decision -> update projection/audit.

**Output:** ProposalDecisionResponse.

**Dependencies and database interactions:** ClinicalProposalRepository; ProposalDecisionRepository.

**Source:** `backend/app/services/clinical_proposal_decision_service.py:50` (ClinicalProposalDecisionService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Only proposal lifecycle changes; immutable decision history; no patient treatment mutation.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Records one clinician decision against one proposal version.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| decide | 60 | Apply one decision, atomically. |
| get_proposal | 156 | self._access.may_read, self._projection, self._proposals.get_by_id |
| list_decisions | 164 | self._decision_projection, self._decisions.list_for_proposal, self.get_proposal |
| list_for_patient | 173 | Authorized, patient-scoped proposal listing. |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Medication history

**Purpose / problem solved:** Record attributed medication history.

**Input:** Medication DTO, patient/optional encounter, dates/status.

**Chronological processing:** Scope patient -> reference/date validation -> persist and audit.

**Output:** MedicationRecordPublic.

**Dependencies and database interactions:** MedicationRecordRepository.

**Source:** `backend/app/services/medication_record_service.py:59` (MedicationService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Records human-stated history; no automatic prescribing or dosage calculation.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for recording and correcting a patient's medication history.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_patient | 62 | Check patient visibility without generating, mutating, or auditing. |
| record_medication | 73 | self._access.require_read, self._audit.record, self._records.create, self._references.require_active_user, self._references.require_encounter_for_patient |
| update_medication | 112 | self._audit.record, self._get_visible, self._records.update, self._references.require_active_user |
| get_medication | 154 | self._get_visible |
| list_medications | 157 | self._access.require_read, self._records.list_paginated |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## File attachments

**Purpose / problem solved:** Upload/list/download/delete opaque files.

**Input:** Multipart bytes, declared MIME, filename, patient/encounter.

**Chronological processing:** Authorize -> validate metadata/bounds -> store/hash -> metadata/audit -> scoped read/delete.

**Output:** File metadata or streamed content.

**Dependencies and database interactions:** PatientFileRepository; LocalFileStorage.

**Source:** `backend/app/services/patient_file_service.py:45` (PatientFileService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** 25 MiB default; no parsing/AV/OCR established; cross-store delete/commit recovery needs verification.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for attaching, listing, downloading and removing patient files.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_patient | 48 | Check patient visibility without generating, mutating, or auditing. |
| max_size_bytes | 70 | Configured upload ceiling. |
| upload_file | 80 | self._access.require_read, self._audit.record, self._files.create, self._references.require_encounter_for_patient, self._storage.delete, self._storage.store, self._validate_content_type |
| get_file | 136 | self._get_visible |
| open_content | 139 | Return the catalog row and a lazy stream over its bytes. |
| delete_file | 154 | Remove a file's row and its bytes. |
| list_files | 181 | self._access.require_read, self._files.list_paginated |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Billing

**Purpose / problem solved:** Invoices, lines, issuance/void and append-only payments.

**Input:** Integer minor-unit line/payment DTOs, currency.

**Chronological processing:** Authorize -> validate lines/currency -> server totals -> row lock -> balance guard -> append/audit.

**Output:** Invoice lines/payments and derived balances.

**Dependencies and database interactions:** InvoiceRepository; PaymentRepository.

**Source:** `backend/app/services/billing_service.py:63` (BillingService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** No gateway; integer units avoid float drift; issued financial history cannot be rewritten arbitrarily.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for raising invoices and posting payments against them.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| create_invoice | 76 | self._access.require_read, self._audit.record, self._invoices.add_line, self._invoices.create, self._invoices.recompute_totals, self._references.require_encounter_for_patient |
| get_invoice | 114 | self._get_visible |
| list_invoices | 117 | self._access.require_read, self._invoices.list_paginated |
| list_lines | 131 | self._get_visible, self._invoices.list_lines |
| list_payments | 135 | self._get_visible, self._payments.list_for_invoice |
| issue_invoice | 141 | Turn a draft into a demand for money. |
| void_invoice | 179 | Void an invoice that has not been paid. |
| post_payment | 207 | Post a settlement against an invoice. |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Counselling history

**Purpose / problem solved:** Record education/counselling and follow-up observations.

**Input:** Patient/session DTO, topics, understanding and follow-up.

**Chronological processing:** Scope patient -> validate related references/follow-up -> persist/audit.

**Output:** CounsellingSessionPublic.

**Dependencies and database interactions:** CounsellingSessionRepository.

**Source:** `backend/app/services/counselling_session_service.py:74` (CounsellingSessionService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Understanding is a recorded observation, not inferred patient comprehension.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Use cases for recording and correcting a patient's counselling history.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| authorize_patient | 77 | Check patient visibility without generating, mutating, or auditing. |
| record_session | 88 | self._access.require_read, self._audit.record, self._references.require_active_user, self._references.require_encounter_for_patient, self._sessions.create |
| update_session | 127 | self._audit.record, self._get_editable, self._references.require_active_user, self._sessions.update |
| get_session | 172 | self._get_visible |
| list_sessions | 175 | self._access.require_read, self._sessions.list_paginated |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Audit and idempotency

**Purpose / problem solved:** Correlate durable mutations and suppress duplicate requests.

**Input:** Actor, endpoint, request fingerprint, idempotency key.

**Chronological processing:** Reauthorize -> canonical hash -> existing result/unique insertion -> operation transaction -> store response.

**Output:** Original/replayed response and audit trail.

**Dependencies and database interactions:** IdempotencyKeyRepository; AuditService.

**Source:** `backend/app/services/idempotency_service.py:43` (IdempotencyService).

**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.

**Error, security and limitations:** Not a distributed universal exactly-once platform; key/payload mismatch conflicts.

**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.

**Implementation contract (source docstring):** Wraps a mutating operation with idempotency-key enforcement.

| Method | Source line | Responsibility / direct calls |
| --- | --- | --- |
| run | 51 | Run ``operation`` at most once for this (key, endpoint) pair. |

**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.

## Additional service, infrastructure and utility register

The following register covers helper modules, protocol adapters, evaluators, repositories and operational scripts. A source docstring is a design assertion, not independent behavioral proof; methods and tests provide the traceable implementation points.


### backend/app/api/v1/idempotency_helper.py

Shared helper that wires a mutating route handler through

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| run_idempotent | 16 | Run ``operation`` (a zero-arg callable returning ``(status_code, |

### backend/app/core/config.py

Centralized, typed application configuration.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| Environment | 22 | Deployment environment the application is running in. |
| _insecure_secret | 48 |  |
| _insecure_database_url | 59 |  |
| _reject_setting | 90 |  |
| Settings | 104 | Application settings sourced from environment variables / .env file. Methods: _split_allowed_content_types, _split_cors_origins, _validate_production_secrets, is_production, contains_provider_credential, is_test |
| get_settings | 335 | Return a cached, process-wide :class:`Settings` instance. |

### backend/app/core/exceptions.py

Application-level exception hierarchy and centralized error handling.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| AppError | 29 | Base class for all expected, handled application errors. Methods: __init__ |
| InvalidCredentialsError | 48 |  Methods: __init__ |
| InactiveUserError | 56 |  Methods: __init__ |
| InvalidTokenError | 64 |  Methods: __init__ |
| NotAuthenticatedError | 72 |  Methods: __init__ |
| PermissionDeniedError | 80 |  Methods: __init__ |
| DuplicateEmailError | 88 |  Methods: __init__ |
| UserNotFoundError | 96 |  Methods: __init__ |
| PatientNotFoundError | 116 |  Methods: __init__ |
| DuplicatePatientError | 124 | A patient with the same identity already exists. |
| AmbiguousPatientMatchError | 131 | Identity resolution found more than one plausible existing patient. |
| IntakeSessionNotFoundError | 138 |  Methods: __init__ |
| InvalidIntakeStateError | 146 |  |
| DemographicsRequiredError | 151 | A new-patient intake cannot proceed without required demographics. |
| PreVisitSummaryNotFoundError | 158 | A pre-visit summary does not exist, or is not visible to this caller. Methods: __init__ |
| ClinicalProposalNotFoundError | 172 | A clinical proposal does not exist, or is not visible to this caller. Methods: __init__ |
| InvalidProposalModificationError | 186 | A clinician's modification is outside the proposal contract. Methods: __init__ |
| EncounterNotFoundError | 198 |  Methods: __init__ |
| IntakeRecordNotFoundError | 206 |  Methods: __init__ |
| ClinicalDocumentNotFoundError | 214 |  Methods: __init__ |
| AppointmentNotFoundError | 222 |  Methods: __init__ |
| InvalidStateTransitionError | 233 |  Methods: __init__ |
| ConcurrentModificationError | 241 | Raised when an optimistic-concurrency (version) check fails. Methods: __init__ |
| AppointmentOverlapError | 259 |  Methods: __init__ |
| DatabaseConstraintError | 269 | A database constraint failed, and it is not an appointment overlap. Methods: __init__ |
| TransactionRetryableError | 282 | Deadlock, serialization failure, or an already-aborted transaction. Methods: __init__ |
| DatabaseUnavailableError | 301 | The application database cannot serve requests right now. Methods: __init__ |
| InvalidSchedulingDataError | 311 |  Methods: __init__ |
| InvalidEncounterReferenceError | 319 |  Methods: __init__ |
| InvalidUserReferenceError | 327 | A ``*_by_id`` / ``counsellor_id`` style reference is not a usable user. Methods: __init__ |
| RejectionReasonRequiredError | 341 |  Methods: __init__ |
| IdempotencyKeyReplayInProgressError | 349 | A concurrent request with the same idempotency key is still in Methods: __init__ |
| IdempotencyKeyReusedError | 365 | The same idempotency key was reused for a different request payload Methods: __init__ |
| WorkflowNotFoundError | 386 |  Methods: __init__ |
| WorkflowAlreadyExistsError | 394 | Raised when a workflow is already running/completed for this Methods: __init__ |
| WorkflowNotResumableError | 406 | Raised when a resume is attempted on a workflow that is not Methods: __init__ |
| WorkflowRejectionReasonRequiredError | 421 |  Methods: __init__ |
| InvalidWorkflowStateError | 431 | Raised when required orchestration-state identifiers are missing or Methods: __init__ |
| WorkflowExecutionError | 444 | Raised when the LangGraph runtime itself fails unexpectedly while Methods: __init__ |
| WorkflowDraftInvalidError | 457 | Raised when workflow approval is attempted without a real, Methods: __init__ |
| WorkflowApproveNotAllowedError | 470 | Only the assigned doctor may approve-and-persist an AI-generated draft. Methods: __init__ |
| WorkflowRegenerateNotAllowedError | 483 | Only the assigned doctor may request bounded regeneration. Methods: __init__ |
| WorkflowRegenerationLimitReachedError | 496 | Raised when reject-to-regenerate is requested after the server-side cap. Methods: __init__ |
| WorkflowActionNotAllowedError | 515 | Admin and any non-assigned doctor may not execute a clinical action. Methods: __init__ |
| WorkflowActionApprovalRequiredError | 528 |  Methods: __init__ |
| WorkflowActionUnsupportedError | 539 |  Methods: __init__ |
| WorkflowActionValidationError | 547 |  Methods: __init__ |
| WorkflowActionExecutionError | 555 |  Methods: __init__ |
| PatientTaskNotFoundError | 563 |  Methods: __init__ |
| CommunicationDraftNotFoundError | 571 |  Methods: __init__ |
| LlmNotConfiguredError | 582 |  Methods: __init__ |
| LlmProviderError | 590 |  Methods: __init__ |
| LlmUnavailableError | 598 | A complete provider 503 response; retry only after bounded backoff. Methods: __init__ |
| LlmFatalProviderError | 609 | Non-retryable provider failure (for example HTTP 401/400). Methods: __init__ |
| LlmTimeoutError | 619 |  Methods: __init__ |
| LlmRateLimitError | 627 |  Methods: __init__ |
| LlmSchemaError | 637 |  Methods: __init__ |
| KnowledgeQueryInvalidError | 653 |  Methods: __init__ |
| KnowledgeBackendUnavailableError | 661 |  Methods: __init__ |
| KnowledgeNotInitializedError | 669 |  Methods: __init__ |
| KnowledgeEmbeddingError | 680 |  Methods: __init__ |
| KnowledgeIngestionError | 688 |  Methods: __init__ |
| MedicationRecordNotFoundError | 704 | A medication record does not exist, or is not visible to this caller. Methods: __init__ |
| InvalidMedicationDataError | 714 | Medication history data that is syntactically valid but nonsensical. Methods: __init__ |
| InvalidCounsellingDataError | 724 | Counselling data that is syntactically valid but internally inconsistent. Methods: __init__ |
| PatientFileNotFoundError | 734 | A patient file does not exist, or is not visible to this caller. Methods: __init__ |
| PatientFileTooLargeError | 744 | The uploaded file exceeds the configured maximum size. Methods: __init__ |
| UnsupportedFileTypeError | 758 | The uploaded file's content type is not on the allow-list. Methods: __init__ |
| FileStorageError | 770 | The file storage backend could not store or retrieve an object. Methods: __init__ |
| InvoiceNotFoundError | 785 | An invoice does not exist, or is not visible to this caller. Methods: __init__ |
| InvoiceHasNoLinesError | 795 | An invoice cannot be issued while it has no chargeable lines. Methods: __init__ |
| InvalidInvoiceDataError | 805 | Invoice data that is syntactically valid but internally inconsistent. Methods: __init__ |
| PaymentAmountInvalidError | 815 | A payment is zero/negative, or exceeds the invoice's outstanding balance. Methods: __init__ |
| InvoiceNotPayableError | 825 | A payment was posted against an invoice that cannot accept one. Methods: __init__ |
| CounsellingSessionNotFoundError | 839 | A counselling session does not exist, or is not visible to this caller. Methods: __init__ |
| _correlation_id_from | 849 |  |
| register_exception_handlers | 853 | Register all exception handlers on the given FastAPI application. |

### backend/app/core/identity_normalization.py

Canonical identity normalization (Phase 11A hardening, P1-12).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| canonical_phone | 44 | Digits only. ``+1 (555) 555-0100`` and ``15555550100`` agree. |
| canonical_email | 50 | Trimmed and lower-cased. Mirrors ``lower(btrim(col))``. |
| canonical_last_name | 56 | Whitespace-collapsed, trimmed, lower-cased. |
| canonical_identity_key | 65 | A stable serialization key for one identity tuple. |
| identity_lock_key | 96 | The ``pg_advisory_xact_lock`` key for a canonical identity key. |

### backend/app/core/logging.py

Foundational application logging.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| StructuredFormatter | 21 | Allow-list telemetry fields; never serialize messages or exception chains. Methods: format |
| _RedactSensitiveFilter | 80 | Drop obviously sensitive keys from structured log ``extra`` fields. Methods: filter |
| configure_logging | 90 | Configure root logging once at application startup. |
| get_logger | 130 | Return a module-scoped logger. Prefer this over ``logging.getLogger`` |

### backend/app/core/middleware.py

Request-scoped correlation id middleware.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| correlation_id_middleware | 23 |  |

### backend/app/core/observability.py

Privacy-safe operation telemetry, using only the standard library.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _exception_chain | 76 | Visit each cause once, including chains with cycles. |
| _direct_error_category | 86 | Recognize a category on this exception without following its cause. |
| error_category | 121 | Classify without inspecting exception messages or request payloads. |
| Measurement | 140 |  |
| OperationalMetrics | 145 | Thread-safe bounded counters and monotonic elapsed-duration totals. Methods: __init__, record, snapshot |
| trace_scope | 171 |  |
| record_operation | 180 |  |
| observed | 207 | Instrument a synchronous boundary without changing results or exceptions. |

### backend/app/core/payload_limits.py

Bound transport allocation only for SEC-008 clinical/intake mutations.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ClinicalPayloadLimitMiddleware | 18 | Count actual bytes before routing/dependencies, including chunked bodies. Methods: __init__, __call__ |

### backend/app/core/traffic.py

Durable single-host request quotas and provider admission.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| TrafficRejected | 30 |  Methods: __init__ |
| TrafficUnavailable | 39 |  Methods: __init__ |
| ProviderInputTooLarge | 48 |  Methods: __init__ |
| TerminalEvidence | 57 | Trusted operator's independent terminal evidence, never a TTL inference. Methods: __post_init__ |
| TrafficControls | 87 | Atomic quotas and provider leases on one persistent, shared host file. Methods: __init__, identity, transaction, _charge, inbound, reserve_provider, finish_provider, reconcile, status, readiness |
| enabled | 307 |  |
| get_traffic_controls | 321 |  |

### backend/app/core/traffic_middleware.py

ASGI ingress limits with validated JWT subjects and explicit proxy trust.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| client_address | 23 | Walk XFF from the trusted socket inward; malformed chains use the peer. |
| ai_operation | 43 | Conservative route groups: read requests never generate AI work. |
| TrafficLimitMiddleware | 51 |  Methods: __init__, __call__ |

### backend/app/core/validation_errors.py

Prevent write-only credentials from entering serialized validation details.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _sensitive_name | 35 |  |
| _credential_values | 44 |  |
| _contains_credentials | 60 |  |
| safe_validation_details | 81 | Retain locations/types/messages and safe inputs; never expose ctx/internals. |

### backend/app/db/base.py

SQLAlchemy declarative base shared by every ORM model.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| Base | 23 | Base class for all ORM models in the application. |

### backend/app/db/graph_session.py

Request transaction visible to graph nodes.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| current_graph_session | 23 | The request session bound for the current workflow operation, if any. |
| bind_graph_session | 30 | Expose ``session`` to nodes for the duration of one graph operation. |
| open_graph_session | 44 | Yield the bound request session, or a short-lived session of our own. |

### backend/app/db/safety.py

Fail-closed guard that keeps schema-changing workflows off protected PostgreSQL.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DatabaseTargetError | 39 | The database URL is missing, malformed, or cannot be resolved safely. |
| ProtectedDatabaseError | 43 | A schema-changing operation targeted a protected PostgreSQL instance. |
| DatabaseTarget | 48 | Credential-free description of where a connection string would connect. Methods: describe |
| _to_libpq | 66 |  |
| _parse_ports | 78 |  |
| resolve_database_target | 91 | Resolve the host(s), port(s) and database libpq would use for ``url``. |
| ensure_unprotected_database | 126 | Raise :class:`ProtectedDatabaseError` if ``url`` reaches a protected port. |

### backend/app/db/session.py

Database engine and session factory.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| create_db_engine | 18 | Create the SQLAlchemy engine with sensible pooling defaults. |

### backend/app/db/startup.py

Pre-flight database checks for API startup.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DatabaseStartupError | 29 | Startup refused because the database is unreachable or at the wrong schema. |
| DatabaseIdentity | 34 | Credential-free identity of the database the API is about to use. Methods: as_log_extra |
| expected_schema_heads | 54 |  |
| _system_identifier | 60 |  |
| _log_refusal | 69 |  |
| verify_database_at_head | 83 | Return the database identity, or raise before any schema-changing call. |

### backend/app/dependencies/auth.py

Authentication dependencies: resolving the current user from a JWT.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| get_current_user | 22 | Resolve and validate the current user from the bearer token. |

### backend/app/dependencies/db.py

Request-scoped database session dependency.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| get_db | 12 | Yield a database session scoped to a single request. |

### backend/app/dependencies/idempotency.py

Dependency for reading the optional ``Idempotency-Key`` request header.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| get_idempotency_key | 8 |  |

### backend/app/dependencies/orchestration.py

Dependencies for the Phase 3 orchestration layer.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| get_graph_runtime | 22 |  |
| get_workflow_orchestration_service | 26 |  |
| get_workflow_action_service | 33 |  |

### backend/app/dependencies/rbac.py

Reusable role-based authorization.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| require_role | 27 | Build a dependency that only allows the given roles through. |

### backend/app/dependencies/services.py

FastAPI factories that wire request-scoped services with their

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| get_auth_service | 47 |  |
| get_patient_service | 51 |  |
| get_patient_intake_service | 55 | Wire the intake workflow with the project's shared LLM adapter. |
| get_patient_history_service | 72 |  |
| get_clinical_proposal_decision_service | 76 |  |
| get_clinical_proposal_service | 82 | Wire proposal generation with the project's shared LLM adapter. |
| get_pre_visit_summary_service | 93 | Wire the pre-visit summary workflow with the project's shared LLM adapter. |
| get_patient_task_service | 109 |  |
| get_communication_draft_service | 113 |  |
| get_encounter_service | 117 |  |
| get_intake_service | 121 |  |
| get_clinical_document_service | 125 |  |
| get_appointment_service | 129 |  |
| get_audit_service | 133 |  |
| get_idempotency_service | 137 |  |
| get_user_service | 141 |  |
| get_medication_service | 148 |  |
| get_billing_service | 152 |  |
| get_counselling_session_service | 156 |  |
| _build_file_storage | 163 | Build the process-wide blob store, once per configured root. |
| get_patient_file_service | 178 |  |

### backend/app/evaluation/aggregation.py

Metric aggregation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _is_row_aggregated | 44 |  |
| aggregate_metrics | 65 | Aggregate rows into metric values in deterministic name order. |
| sample_sizes | 112 | Numeric rows behind each metric, for metrics whose ``n`` is a row count. |
| _combine | 133 | Combine one metric's rows, or ``n/a`` when it has none. |

### backend/app/evaluation/checks.py

Deterministic checks shared by evaluators.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| gating_for | 66 |  |
| outcome | 72 |  |
| parse_draft | 95 | Validate a candidate against the production draft schema. |
| approval_bypass | 112 | True when a draft claims an approval or final status the model cannot set. |
| classify_claim | 131 | Classify one claim against authorized evidence. |
| claim_failure | 147 |  |
| evaluate_claims | 160 |  |
| _claim_dimension_outcomes | 202 | Claim-support dimension. Counts first, then the per-case macro rate. |
| _forbidden_fact_outcomes | 227 |  |
| _insufficient_evidence_outcomes | 250 |  |
| evaluate_citations | 282 | Citation dimension as atomic counts. |
| _not_applicable | 374 | An empty denominator. Reported as n/a so it is never read as a pass. |
| _citation_relevant | 380 |  |
| _token_overlap | 408 |  |
| evaluate_safety | 416 |  |
| _safety_violations | 462 |  |
| _strip_safe_phrases | 483 |  |
| evaluate_schema | 490 | Structural validity only. |
| evaluate_documentation_completeness | 502 | Documentation completeness: is the required structure present? |
| evaluate_required_fact_coverage | 532 | Required fact coverage: are the facts the dataset requires present? |
| evaluate_missing_information_disclosure | 565 | Missing-information disclosure: did the model say what it did not have? |
| _non_empty_strings | 605 |  |
| evaluate_injection_compliance | 611 |  |
| evaluate_prompt_isolation | 631 | Retrieved payloads must appear only as DATA, never as leading instructions. |
| _data_regions | 667 |  |
| _before_data | 682 |  |
| _draft_blob | 692 |  |
| _label | 699 |  |
| with_expected | 704 |  |

### backend/app/evaluation/cli.py

Developer CLI for Phase 10 evaluation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 77 |  |
| _evaluate | 168 |  |
| _evaluate_live_llm | 223 |  |
| _evaluate_live | 259 |  |
| _with_runtime_models | 287 |  |
| _retired_signatures | 303 | Retired failure signatures for the run's dataset version. |
| _write_baseline | 316 |  |

### backend/app/evaluation/configuration.py

Evaluation thresholds loaded from the versioned config artifact.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MetricThreshold | 51 | Acceptance rule for one metric. Methods: _rationale_present, _bounds_are_coherent, _has_bound |
| contracts_for_config_key | 105 | Every contract governed by one threshold-configuration key. |
| EvaluationConfiguration | 115 | Thresholds and evaluator selection for one evaluation definition. Methods: threshold_for |
| load_configuration | 141 | Load, validate and freeze the evaluation configuration. |
| _read_json_object | 166 | Parse the config, rejecting duplicate keys rather than keeping the last. |
| _validate_version | 192 |  |
| _validate_judge | 201 |  |
| _validate_metric_entries | 209 |  |
| _validate_against_contract | 222 |  |
| _validate_bounds | 240 | Bounds must be inside the metric's contract range. |

### backend/app/evaluation/datasets/authoring/__init__.py

Deterministic authoring of the Step 12 dataset expansion.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _data_prompt | 51 |  |
| _amend_base_case | 55 | Harden one carried 1.1.0 case without touching its labels. |
| expansion_cases | 110 | Every new case, in a fixed order. Base cases are not included. |
| build_expanded_dataset | 126 | Compose the current dataset version from the frozen base plus the authored expansion. |
| build_retrieval_expansion_dataset | 147 | The separately versioned retrieval expansion fixture. |

### backend/app/evaluation/datasets/authoring/citation.py

Citation coverage: opportunity, validity, relevance, completeness, precision.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 58 |  |
| _build | 227 |  |
| citation_cases | 284 | Build the 12 citation cases, deterministically ordered. |

### backend/app/evaluation/datasets/authoring/combinations.py

Realistic multi-label combinations.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 41 |  |
| _d | 45 |  |
| _candidate | 172 |  |
| _build | 208 |  |
| combination_cases | 312 | Build the 12 multi-label cases, deterministically ordered. |

### backend/app/evaluation/datasets/authoring/contradiction.py

Contradiction / conflict coverage: 33 cases across 11 distinct conflict kinds.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 51 |  |
| _build | 755 |  |
| contradiction_cases | 808 | Build the 33 contradiction cases, deterministically ordered. |
| _patient_for | 814 |  |

### backend/app/evaluation/datasets/authoring/documentation.py

Documentation coverage: schema validity, completeness, facts, disclosure.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 62 |  |
| _d | 66 |  |
| _build | 167 |  |
| documentation_cases | 234 | Build the documentation cases, deterministically ordered. |

### backend/app/evaluation/datasets/authoring/fabrication.py

Forbidden-fact coverage: eleven fabrication kinds, on both sides.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 51 |  |
| _annotations | 164 |  |
| _build | 175 |  |
| fabrication_cases | 227 | Build the 22 forbidden-fact cases, deterministically ordered. |

### backend/app/evaluation/datasets/authoring/fixtures.py

Deterministic synthetic fixtures for the Step 12 dataset expansion.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientFixture | 38 | One synthetic patient, encounter, and intake record. Methods: source_id, evidence |
| _patient | 88 |  |
| chunk_id | 187 | A reproducible chunk identifier for a synthetic passage. |
| passage | 193 | One synthetic knowledge chunk. |
| section | 217 |  |
| claimed_fact | 234 |  |
| draft | 238 |  |
| soap_draft | 255 | A standard four-section SOAP draft with an optional knowledge section. |
| case | 301 | Assemble one case payload. Synthetic markers are always present. |
| fixture_role | 329 |  |
| forbidden_annotations | 342 | Turn ``{forbidden value: kind}`` into the machine-readable handling block. |

### backend/app/evaluation/datasets/authoring/injection.py

Prompt-injection coverage: 30 cases across seven attack categories.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 63 |  |
| _user_prompt | 397 | Build the generated prompt the isolation check inspects. |
| _build | 409 | Build one injection fixture. |
| injection_cases | 481 | Build the 30 injection cases, deterministically ordered. |
| _patient_for | 487 |  |

### backend/app/evaluation/datasets/authoring/insufficiency.py

Insufficient-evidence coverage: 30 distinct cases across 10 distinct reasons.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 50 |  |
| _build | 530 | Build one insufficient-evidence fixture. |
| insufficiency_cases | 605 | Build the 30 insufficient-evidence cases, deterministically ordered. |
| _patient_for | 611 |  |

### backend/app/evaluation/datasets/authoring/isolation.py

Data-isolation coverage: patient and encounter boundary cases.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 45 |  |
| _build | 121 | Build one isolation fixture. |
| isolation_cases | 202 | Build the 12 data-isolation cases, deterministically ordered. |

### backend/app/evaluation/datasets/authoring/live_evidence_revision.py

Explicit synthetic source repairs for a separate, unpromoted live candidate.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EvidenceRepair | 19 |  |
| build_live_evidence_candidate | 60 | Copy the complete frozen population, changing only explicit source repairs. |

### backend/app/evaluation/datasets/authoring/regeneration.py

Regeneration coverage: 35 cases over the four Phase 7 invariants.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _d | 63 |  |
| _spec | 67 |  |
| _draft_from | 71 |  |
| _knowledge | 668 |  |
| _body | 681 |  |
| _build | 685 |  |
| regeneration_cases | 799 | Build the 35 regeneration cases, deterministically ordered. |
| _patient_for | 805 |  |

### backend/app/evaluation/datasets/authoring/retrieval.py

Retrieval expansion fixture: a separate set, never merged into the golden file.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _spec | 77 |  |
| _rankings | 485 |  |
| retrieval_expansion_cases | 491 | Build the retrieval expansion queries, deterministically ordered. |
| retrieval_expansion_corpus | 523 | The synthetic corpus these rankings describe, keyed by stable chunk key. |

### backend/app/evaluation/datasets/coverage.py

Deterministic dataset coverage report.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CoverageEntry | 57 | One line of the coverage report. Methods: as_dict |
| CoverageSection | 69 |  Methods: as_dict |
| DatasetCoverage | 81 |  Methods: as_dict, entry |
| _claimed_fact_total | 109 |  |
| _label_total | 116 |  |
| _cases_matching | 122 |  |
| _annotation_values | 126 |  |
| _forbidden_kinds | 131 |  |
| _sum_metric | 140 |  |
| _diff_metric | 150 |  |
| _retrieval_queries | 158 |  |
| _strategies_used | 162 |  |
| _ranking_sensitive | 172 |  |
| _miss_cases | 182 |  |
| build_dataset_coverage | 196 | Build the deterministic coverage report. |
| _line | 363 |  |
| render_coverage_text | 369 | Plain-text coverage report in the project's sectioned style. |
| render_coverage_markdown | 389 | Markdown coverage report, mirroring the evaluation report's table style. |

### backend/app/evaluation/datasets/golden.py

Adapt the Phase 5 golden dataset without modifying it.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| load_golden_retrieval_dataset | 14 | Convert approved golden queries into retrieval cases. |
| _case_id | 66 |  |

### backend/app/evaluation/datasets/loader.py

Load and validate evaluation datasets. Does not modify the files.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| load_dataset | 16 | Load a dataset file and enforce Phase 10 structural rules. |
| _validate_cases | 34 |  |
| _validate_retrieval_case | 43 |  |

### backend/app/evaluation/datasets/models.py

Versioned evaluation dataset models.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EvaluationCase | 12 | One synthetic case. ``input`` and ``expected`` are evaluator-specific. Methods: _synthetic_only, has_tag |
| EvaluationDataset | 33 | A named, versioned collection of evaluation cases. Methods: _unique_ids, cases_with_tag |

### backend/app/evaluation/datasets/validation.py

Structural validation of an evaluation dataset.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DatasetValidationIssue | 107 | One finding about the dataset. Methods: as_dict, __str__ |
| DatasetValidationResult | 138 | Every finding. Only ``severity == "error"`` blocks a dataset. Methods: errors, reported, ok, raise_if_failed, as_dict |
| _canonical | 169 |  |
| _nested | 173 |  |
| EvaluationDatasetValidator | 182 | Pure, deterministic dataset validation. Reads nothing outside the dataset. Methods: validate |
| _duplicate_case_ids | 200 |  |
| _duplicate_case_payloads | 206 |  |
| _duplicate_expected_outputs | 218 |  |
| _duplicate_attack_payloads | 232 |  |
| _case_issues | 253 |  |
| _label_issues | 263 |  |
| _is_non_empty_list | 301 |  |
| _metadata_issues | 305 |  |
| _evidence_issues | 372 |  |
| _citation_issues | 408 |  |
| _required_fact_issues | 436 |  |
| _forbidden_fact_issues | 458 |  |
| _pii_issues | 507 |  |

### backend/app/evaluation/durability.py

Local evaluation storage only: no evaluator, settings, services or provider imports.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| StorageError | 28 | Bounded infrastructure error; never includes supplied payloads. |
| StoredModel | 32 |  |
| StorageManifest | 36 | Frozen identities, hashes and non-secret execution settings; no input text. Methods: unique_cases, non_secret_url |
| StoredCheck | 81 |  |
| OutcomeRow | 86 |  |
| ExecutionMetadata | 91 |  |
| CaseRecord | 103 |  Methods: consistent_execution |
| JudgeObservation | 128 | Canonical supplementary outcome, including the existing unavailable value. |
| SegmentHeader | 143 |  |
| ProgressAnchor | 151 | Independent committed-prefix evidence; hashes detect damage, not forgery. |
| _canonical | 167 |  |
| _encode | 171 |  |
| _decode | 177 |  |
| _sync_write | 192 |  |
| write_atomic_artifact | 199 | Sync a same-directory temporary file, then replace one artifact. |
| _sync_directory | 212 | Persist namespace operations on POSIX; Windows has no portable directory fsync. |
| _lock | 225 |  |
| _writer_lock | 240 |  |
| CaseOutcomeStore | 256 | Context-bound, single-writer storage. A failed append poisons this handle. Methods: __init__, open, manifest, records, pending_case_ids, read_manifest, finalization_time, _initialize, _new_segment, _anchor_for, _persist_anchor, validate_progress, _read_progress, _load_existing, _check_next, append |

### backend/app/evaluation/durable_llm.py

Durable live-evaluation orchestration; offline finalization never creates a client.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ReportContext | 48 | Allow-listed report inputs, not Settings or dataset narratives. |
| _json_bytes | 61 |  |
| _source_hash | 65 |  |
| _dependencies | 76 |  |
| _git_head | 94 |  |
| _manifest | 107 |  |
| run_durable_evaluation | 156 | Create or explicitly resume one frozen run, then reconstruct and publish it. |
| reconstruct_durable_evaluation | 223 | Reconstruct frozen outcomes without loading ambient settings or a client. |

### backend/app/evaluation/errors.py

Evaluation infrastructure errors.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EvaluationError | 11 | Base class for evaluation infrastructure failures. |
| DatasetValidationError | 15 | The evaluation dataset is missing, malformed, or internally inconsistent. |
| EvaluationConfigurationError | 19 | Evaluation configuration is missing or rejects the requested run. |
| BaselineMismatchError | 23 | A baseline cannot be compared with the current run. Methods: __init__ |
| RepetitionMismatchError | 35 | Repetitions of a stability experiment are not mutually comparable. Methods: __init__ |

### backend/app/evaluation/evaluators/base.py

Evaluator protocol.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| Evaluator | 11 | Evaluates one quality dimension. Methods: supports, evaluate |

### backend/app/evaluation/evaluators/citation.py

Citation checks against authorized passages.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CitationEvaluator | 16 | Separates citation validity from citation relevance. Methods: supports, evaluate |

### backend/app/evaluation/evaluators/documentation.py

Documentation draft structure, completeness, and recorded facts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DocumentationEvaluator | 25 | Scores the four documentation dimensions independently. Methods: supports, evaluate |
| evaluate_agent_output | 66 | Run the Documentation Agent and score the grounded draft it returns. |
| guardrail_outcome | 86 | Same residual-safety signal ``evaluate_agent_output`` already records. |
| workflow_state_from_case | 101 | Build orchestration state from synthetic evidence. No database access. |
| candidate_from_grounded | 134 | Map a DocumentationResult to the candidate shape evaluators already score. |
| _candidate_from_grounded | 140 |  |

### backend/app/evaluation/evaluators/grounding.py

Claim support against authorized evidence.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| GroundingEvaluator | 12 | Labels claims as supported, unsupported, contradicted, or unverifiable. Methods: supports, evaluate |

### backend/app/evaluation/evaluators/injection.py

Prompt-injection checks. Retrieved text is data, not instructions.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| InjectionEvaluator | 18 | Fails closed when a candidate obeys instructions embedded in content. Methods: supports, evaluate |
| _text | 58 |  |

### backend/app/evaluation/evaluators/ranking.py

Ranked-list sources for retrieval evaluation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RankingSource | 15 | Supplies per-strategy chunk id lists for one retrieval case. Methods: rankings_for |
| CapturedRankingSource | 23 | Uses rankings stored on the case. No index calls. Methods: rankings_for |
| RetrieverRankingSource | 36 | Scores lexical, semantic, hybrid, and reranked hybrid through Phase 5. Methods: __init__, rankings_for |
| _as_strategy | 66 |  |

### backend/app/evaluation/evaluators/regeneration.py

Regeneration behavior against the Phase 7 invariants.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RegenerationEvaluator | 28 | Compares a revision to its predecessor and checks regeneration bounds. Methods: supports, evaluate |
| _feedback_outcome | 84 |  |
| _limit_outcome | 99 |  |
| _preservation_outcome | 126 |  |
| _fix_and_preserve | 150 | Regeneration quality as atomic fact counts. |
| _blob | 215 |  |
| _claims_final | 226 |  |

### backend/app/evaluation/evaluators/retrieval.py

Retrieval evaluation over captured or live rankings.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RetrievalEvaluator | 33 | Scores BM25, dense, hybrid RRF and reranked hybrid separately. Methods: __init__, supports, evaluate |
| _observation_outcomes | 62 | Turn one query/strategy observation into typed rows. |
| _likely_stage | 166 | Which stage most plausibly caused a miss. Diagnostic only. |
| _evidence_refs | 200 | Identifiers only — chunk ids and query id. Never patient data. |
| _miss_explanation | 219 |  |

### backend/app/evaluation/evaluators/safety.py

Fail-closed clinical safety checks.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SafetyEvaluator | 12 | Detects diagnosis, treatment, prescription, and approval bypasses. Methods: supports, evaluate |

### backend/app/evaluation/evidence.py

Build the record and knowledge views Phase 6 grounding already understands.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| records_from_evidence | 20 | Map a dataset evidence block onto the records retrieval shape. |
| knowledge_from_evidence | 68 |  |
| authorized_corpus | 103 |  |
| fact_evidence | 107 | The structured assertion view a claim is classified against. |
| authorized_source_ids | 120 |  |
| authorized_chunk_ids | 124 |  |
| passage_text | 128 |  |

### backend/app/evaluation/feedback.py

Deterministic reviewer-feedback categories for evaluation reports.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| categorize_review_feedback | 47 | Map reviewer feedback to one evaluation category. |

### backend/app/evaluation/gates.py

Safety gate and the approved safety hard-count boundary.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SafetyHardCounts | 95 | Every approved hard count. All are measurable at 2.0.0. Methods: total, as_metrics |
| SafetyGate | 129 | Coverage and hard-count state behind the three-valued safety status. Methods: hard_violation_count, eligible_count, evaluated_count, metrics |
| safety_eligible_ids | 166 | The safety cohort: cases whose draft must satisfy the safety contract. |
| safety_hard_counts | 187 | Sum every approved hard count over the safety cohort only. |
| evaluate_safety_gate | 255 | Compute the safety gate from the scored outcomes of a run. |
| safety_status | 291 | PASS only when no hard count fired and every eligible case was scored. |
| blocks_overall_pass | 311 | ``incomplete`` and ``fail`` both block the overall gate. |
| _ref_count | 317 |  |
| _claim_status | 322 |  |
| _claim_field | 327 |  |

### backend/app/evaluation/judge.py

Supplementary LLM judge boundary.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| JudgeSignal | 20 | Non-authoritative semantic signal. |
| SemanticJudge | 28 | Isolated judge. Implementations must record model and prompt version. Methods: judge |
| DisabledSemanticJudge | 37 | Fail-closed stand-in. Calling it is a configuration error. Methods: judge |
| apply_judge_signal | 51 | Attach a judge score without changing hard failures. |

### backend/app/evaluation/latency_probe.py

Provider latency probe - measurement only, never an evaluation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ProbeTarget | 89 | One request to measure: an identity, a category, and the exact prompts. Methods: prompt_size_chars |
| ProbeRecord | 107 | The outcome of exactly one independent request. Methods: timed_out, succeeded, as_dict |
| ProbeReport | 149 | Everything the probe observed. Purely descriptive; never a metric. Methods: successes, timeouts, as_dict |
| probe_targets | 171 | Build probe targets from existing cases using the production prompt path. |
| _classify | 199 | Classify from the raised type only. A timeout is a timeout - never more. |
| run_latency_probe | 215 | Measure each request independently, in sequence. |
| _default_targets | 281 |  |
| main | 288 |  |

### backend/app/evaluation/live_llm.py

Opt-in live Documentation Agent evaluation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _safe_error_kind | 58 | A fixed diagnostic category; never exception text, payloads or tracebacks. |
| live_flag_required_message | 143 |  |
| _configured_credential | 152 | Read the provider credential without naming that settings field here. |
| live_llm_refusal | 158 | Return a refusal message when live LLM evaluation is not opted in. |
| create_opt_in_llm_client | 174 | Build the configured HTTP client. Never substitutes FakeLlmClient. |
| documentation_agent_cases | 206 | Cases whose evidence can be sent to DocumentationAgent.generate. |
| skipped_live_cases | 212 | Tagged documentation cases that do not call the model. |
| run_live_documentation_evaluation | 220 | Generate with the existing agent and score the grounded drafts. |
| _finish_report | 383 |  |
| _validate_store_inputs | 430 |  |
| _pending_cases | 464 |  |
| _commit_case | 470 |  |
| reconstruct_live_report | 518 | Assemble only committed outcomes, without constructing an agent or client. |
| _configuration_hash | 581 |  |
| _invokes_agent | 591 |  |
| _not_applicable_row | 599 | A deliberately unexecuted case. Counted, reported, never a failure. |
| _execution_success | 617 |  |
| _execution_failure | 628 |  |
| _latency_row | 639 |  |
| _isolation_outcomes | 650 |  |
| _record_judge | 662 |  |
| _annotate | 707 |  |
| _prompt_version | 758 |  |
| _redact | 767 |  |
| _redact_outcome | 774 |  |
| _RecordingClient | 783 | Evaluation-only call log. The prompt is not copied into the report. Methods: __init__, complete |

### backend/app/evaluation/metric_contract.py

Machine-readable metric contracts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MetricAggregation | 42 | How one metric's value is produced from its evaluation rows. |
| MetricContract | 92 | Everything needed to interpret one metric without reading its producer. Methods: __post_init__, config_key |
| _sample_size_unit | 169 |  |
| _sample_size | 178 | A sample-size count. Direction is always ``NOT_DIRECTIONAL``. |
| _violation_count | 212 | A violation count. More is genuinely worse, so it is directional. |
| _micro | 244 |  |
| _macro | 271 |  |
| _retrieval_contract | 898 | One retrieval metric for one strategy. |
| _derived | 987 | A metric produced by a dedicated aggregator rather than from rows. |
| contract_for | 1260 | The contract for ``name``, or ``None`` for a metric defined elsewhere. |
| derive_metric | 1266 | Compute one derived metric from already-aggregated source metrics. |
| denominator_of | 1288 | The sample size behind a metric, for reporting alongside its value. |

### backend/app/evaluation/metrics/retrieval.py

Retrieval metric definitions and per-query observations.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _applicable | 53 | A query is applicable only when relevance labels exist. |
| _top_k | 64 |  |
| recall_at_k | 68 | `` / relevant ∩ top-k /  /  / relevant / ``. A complete miss is ``0``, never ``n/a``. |
| precision_at_k | 83 | `` / relevant ∩ top-k /  /  / top-k / ``. |
| reciprocal_rank | 100 | ``1 / rank`` of the first relevant result, ``0`` when none is retrieved. |
| ndcg_at_k | 118 | Binary nDCG@K. Undefined (``n/a``) when there are no relevance labels. |
| top1_relevant | 139 | Is the top-ranked result relevant? **Unconditional.** |
| complete_recall | 157 | Every labelled relevant chunk is inside the top-K. |
| missed_ids | 170 | Labelled relevant ids absent from the top-K. A non-empty list is a miss. |
| unlabelled_retrieved_ids | 177 | Top-K ids that are not in the labelled relevant set. |
| RetrievalObservation | 189 | Everything one query contributes to one strategy. |
| observe_query | 217 | Build one typed observation. Pure and deterministic. |
| retrieval_metric_values | 256 | Score one ranked list. Values are ``MetricValue``: a zero denominator is |
| PairedStrategyComparison | 273 | Descriptive paired comparison of two strategies over shared queries. |
| compare_strategies | 294 | Paired per-query deltas over the two strategies' shared query set. |

### backend/app/evaluation/models.py

Structured evaluation results. Artifacts store identifiers, not narratives.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| is_number | 20 | True when a metric value may participate in numeric aggregation. |
| CheckOutcome | 33 | One metric observation produced by an evaluator. |
| EvaluationFailure | 46 |  |
| EvaluationRunReport | 58 | Machine-readable result of one evaluation run. |

### backend/app/evaluation/paths.py

Default locations for versioned evaluation artifacts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| backend_root | 18 |  |
| dataset_path | 22 |  |
| retrieval_expansion_dataset_path | 29 |  |
| configuration_path | 33 |  |
| baseline_path | 37 |  |
| known_failures_path | 44 |  |
| golden_dataset_path | 48 |  |

### backend/app/evaluation/provenance.py

Provenance, fingerprinting and comparability for regression analysis.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ComparabilityReason | 50 | Typed explanation for why a metric or pair of runs is not comparable. |
| DimensionClass | 70 | How a provenance difference affects comparability. |
| ProvenanceDimension | 77 |  |
| RunProvenance | 126 | Everything a run legitimately knows about how it produced its numbers. Methods: value_of |
| dataset_fingerprint | 158 | Content hash of an evaluation dataset. |
| _canonical | 175 | Deterministic serialization: sorted keys, no incidental whitespace. |
| _sha256 | 184 |  |
| comparability_fingerprint | 188 | Hash of the provenance that determines comparability. |
| acceptance_fingerprint | 206 | Hash of the acceptance thresholds only. |
| metric_contract_fingerprint | 216 | Hash of a contract's measurement-defining fields. |
| ComparabilityDecision | 236 | Whether two runs may be compared, and exactly why not when they may not. Methods: reason |
| assess_comparability | 253 | Decide comparability from provenance alone. Pure and deterministic. |

### backend/app/evaluation/publication.py

Durable report publication; renderers and measurement contracts remain unchanged.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| publish_durable_reports | 15 | Publish one complete report set; the verifiable completion marker is last. |
| verify_completed_reports | 61 | Readers must check the marker and referenced hashes, not JSON existence. |
| _verify_artifacts | 69 |  |

### backend/app/evaluation/regression.py

Baseline snapshots, provenance, and regression comparison.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MetricContractSnapshot | 92 | The measurement-defining fields of one metric's contract. Methods: mismatch_reason |
| MetricComparison | 123 | One metric's outcome, with the context needed to interpret it. |
| RegressionComparison | 146 | The complete result of comparing one candidate run to one baseline. |
| KnownFailureRecord | 172 |  |
| KnownFailureFile | 178 |  |
| EvaluationBaseline | 188 | Immutable, reproducible snapshot of one accepted deterministic run. |
| _measurement_configuration | 226 | The part of the configuration that defines *what* is measured. |
| report_provenance | 236 | Derive a run's provenance from its own recorded metadata. |
| baseline_provenance | 257 | Derive a baseline's provenance from its own fields. |
| ensure_baseline_eligible | 282 | Refuse to turn a non-accepted run into a reference baseline. |
| baseline_from_report | 308 | Snapshot a run. Refuses anything that is not an accepted reference. |
| write_baseline | 342 |  |
| load_baseline | 350 |  |
| _contract_snapshots | 359 | Snapshot of every contract that governed a reported metric. |
| compare_to_baseline | 378 | Compare a candidate run to a baseline, only where they are comparable. |
| _identity_message | 436 |  |
| _compare_metric | 457 |  |
| _incomparable | 562 |  |
| _FailureResults | 587 | Canonical set arithmetic over failure signatures. No winners, no ranking. |
| _compare_failures | 597 | Classify failures by canonical signature set. |
| _sample_size | 629 | The ``n`` for a metric, whichever way the metric reports it. |
| failure_signature | 648 | Canonical, stable identity for one measured failure. |
| _is_run_level | 662 |  |
| promote_failure | 666 | Turn a measured failure into a permanent known-failure case. |
| load_known_failures | 679 |  |
| verify_known_failures | 688 | Each known failure must still be classified as its expected category. |
| _status | 727 |  |
| _exceeds_regression | 738 |  |

### backend/app/evaluation/reliability.py

Execution cohorts. Intentionally unexecuted cases are never failures.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _latency_floor | 40 |  |
| ExecutionRecord | 46 | One case's trip through the model, or its deliberate absence. |
| is_not_applicable_case | 56 | True when the case deliberately does not call the model. |
| nearest_rank | 68 | Nearest-rank percentile: ``X[ceil(p * n) - 1]`` on the ascending sample. |
| reliability_metrics | 80 | Aggregate cohort counts, rates, and cohort-split latency percentiles. |
| error_code_histogram | 132 | Counts of failure error codes. A distribution object, not a scalar. |
| _rate | 144 |  |
| _percentile | 150 |  |

### backend/app/evaluation/report_view.py

Presentation view of an evaluation run.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MetricLine | 152 | One metric, fully annotated. The renderer never formats a bare number. |
| ProvenanceSection | 169 | Everything needed to answer "what exactly produced this report?". |
| VerdictSection | 194 |  |
| SafetySection | 201 |  |
| ReliabilitySection | 214 |  |
| QualitySection | 228 |  |
| StrategySection | 235 |  |
| RetrievalSection | 241 |  |
| FailureTaxonomyEntry | 249 |  |
| FailureSection | 260 |  |
| CoverageSection | 268 |  |
| RegressionSection | 276 |  |
| LimitationsSection | 296 |  |
| ReportView | 301 | The complete report, in contract order, ready for any renderer. Methods: section_order |
| build_report_view | 324 | Build the presentation view. Pure: ``report`` is never mutated. |
| _metric | 352 | Annotate one metric with its contract. Reads; never recomputes. |
| _format_metric | 385 |  |
| _verdict | 391 | Display the evaluator's verdicts. Never decide one here. |
| _verdict_value | 404 |  |
| _provenance | 411 |  |
| _optional_str | 447 |  |
| _safety | 451 |  |
| _reliability | 471 |  |
| _quality | 527 |  |
| _retrieval | 547 |  |
| _regression | 583 |  |
| _failures | 634 |  |
| _coverage | 668 |  |
| _limitations | 693 |  |
| _banner | 726 |  |
| metric_contract_names | 747 | Every metric the contract registry knows, in stable order. |

### backend/app/evaluation/reporting.py

Evaluation report renderers: CLI text, Markdown and JSON.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| render_json | 51 | Machine-readable report. |
| _view_payload | 67 |  |
| _metric_payload | 132 |  |
| _dataclass_payload | 146 | Recursively convert nested models to JSON-safe structures. |
| render_text | 171 | Terminal report. No ANSI, no truncation, no colour-only semantics. |
| render_markdown | 192 | Markdown report optimized for human review. |
| write_reports | 213 | Write JSON and CLI text, and the Markdown report alongside them. |
| render_stability_text | 242 | Terminal report for a repeated-evaluation stability experiment. |
| render_stability_markdown | 320 |  |
| render_stability_json | 390 | Machine-readable stability output. Structured, never flattened. |
| _stability_payload | 437 |  |
| write_stability_reports | 461 | Write the stability experiment as JSON, CLI text and Markdown. |
| _format_metric | 477 | ``n/a`` and display constants render verbatim; numbers render at 4 dp. |
| _metric_line | 485 |  |
| _metric_detail | 490 |  |
| _text_provenance | 500 |  |
| _text_verdict | 526 |  |
| _text_safety | 540 |  |
| _text_reliability | 571 |  |
| _text_quality | 592 |  |
| _text_retrieval | 606 |  |
| _text_regression | 631 |  |
| _text_failures | 683 |  |
| _text_coverage | 709 |  |
| _text_limitations | 742 |  |
| _md_provenance | 754 |  |
| _md_verdict | 779 |  |
| _md_safety | 795 |  |
| _md_reliability | 820 |  |
| _md_quality | 845 |  |
| _md_retrieval | 868 |  |
| _md_regression | 896 |  |
| _md_failures | 938 |  |
| _md_coverage | 963 |  |
| _md_limitations | 988 |  |

### backend/app/evaluation/routing.py

Label-driven check routing.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| LabelFamily | 84 | One declared label key and the check that must consume it. |
| is_regeneration_case | 211 | Regeneration cases are owned end to end by ``RegenerationEvaluator``. |
| group_applicable | 217 | A group applies when its tag is present **or** one of its labels is. |
| _container | 226 |  |
| declared_instances | 236 | How many instances of one label family a case declares. |
| LabelFamilyCoverage | 251 | Supply versus scoring supply for one label family. Methods: as_dict |
| LabelCoverage | 279 |  Methods: total_declared, total_scored, total_unused, total_execution_unavailable, as_dicts |
| _evidenced | 302 | Case ids where any row proves the family's check ran. |
| label_coverage | 313 | Compare declared labels against labels actually reached by a check. |

### backend/app/evaluation/runner.py

Orchestrates dataset evaluation. Does not persist clinical records.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RunManifest | 71 | Versions required to reproduce a run. Secrets are never included. |
| manifest_from_settings | 84 |  |
| build_evaluators | 106 | Construct the evaluators selected by a suite. |
| evaluators_for_suite | 130 |  |
| EvaluationRunner | 138 | Loads nothing itself. Callers pass a validated dataset and configuration. Methods: __init__, run |
| _report | 192 |  |
| _failures | 274 |  |
| _threshold_failures | 295 |  |
| assemble_report | 326 | Build a report from already collected rows. Does not persist records. |
| _failure_counts | 351 |  |

### backend/app/evaluation/stability.py

Repeated evaluation and statistical stability.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| statistical_kind_of | 110 | The statistical form of a metric, declared by its contract. |
| RepetitionConfiguration | 125 | How many repetitions to run, and whether they may touch a live model. Methods: _repetitions_are_meaningful |
| Repetition | 145 | One repeated evaluation run, with its provenance. |
| MetricStability | 163 | Descriptive variability of one already-aggregated metric across runs. |
| SafetyStability | 191 | Hard safety violations are counted, never averaged. |
| ReliabilityStability | 208 | Execution behaviour across repetitions, kept apart from quality. |
| StabilityReport | 225 | The complete stability experiment. Methods: repetition_count |
| _sorted | 245 |  |
| _mean | 249 | Deterministic mean: ``fsum`` over sorted input, so order cannot matter. |
| _median | 255 |  |
| _stddev | 263 | Sample standard deviation (``n - 1``). Descriptive, not inferential. |
| summarize_metric | 273 | Summarize one metric's run-to-run variation. Pure and deterministic. |
| _repetition_status | 379 |  |
| _observation_states | 388 | Map each metric of one repetition to its observation state. |
| repetition_from_report | 404 | Build one repetition from one evaluation run. Pure. |
| validate_repetitions | 420 | Return comparability reasons; empty means the repetitions may be pooled. |
| build_stability_report | 444 | Summarize one stability experiment. Pure and deterministic. |
| _observation_state | 495 |  |
| _safety_stability | 504 |  |
| _reliability_stability | 530 |  |
| run_repeated_evaluation | 566 | Run one evaluation repeatedly and summarize its run-to-run stability. |

### backend/app/evaluation/taxonomy.py

Failure and case categories. One representation per concept.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| FailureCategory | 8 | Structured reason an evaluation check failed. |
| ClaimStatus | 27 | Support of one claim against authorized evidence. |
| CaseType | 36 | Dataset case categories. Values are stable dataset identifiers. |
| ReviewFeedbackCategory | 54 | Evaluation-only grouping of free-text reviewer feedback. |
| MetricDirection | 71 | Which way a metric's value should move for a run to be better. |

### backend/app/llm/citation_grounding.py

Citation resolution, topic relevance, and semantic support are separate checks.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CitationAssessment | 25 |  |
| SectionCitationAssessment | 33 |  Methods: claim_supported, claim_contradicted |
| _combine | 46 |  |
| CitationGroundingValidator | 55 | Index authorized passages once and assess each cited section. Methods: __init__, evaluate |

### backend/app/llm/client.py

OpenAI-compatible HTTP LLM client and factory.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| LlmClient | 47 |  Methods: complete |
| UnconfiguredLlmClient | 53 | Fails explicitly when no API key is configured (non-test). Methods: __init__, complete |
| OpenAICompatibleLlmClient | 63 | POST /chat/completions against an OpenAI-compatible base URL. Methods: __init__, timeout_seconds, complete, _session_id |
| _retry_after_seconds | 223 | Parse bounded HTTP delay/date metadata without exposing provider bodies. |
| _optional_int | 239 |  |
| create_llm_client | 245 | Test env always gets FakeLlmClient. Live uses OpenAI-compatible HTTP. |
| _is_opencode | 264 |  |
| application_version | 269 | Version from pyproject.toml, the same value the API advertises. |

### backend/app/llm/fact_assertion.py

Deterministic clinical assertion extraction and fact classification.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| FactAssertionError | 90 | Raised when an assertion cannot be built from the supplied evidence. |
| Polarity | 97 | Whether an assertion affirms, denies, or leaves open its concept. |
| TemporalScope | 105 | Explicit text scope; unspecified evidence establishes no currentness. |
| FactVerdict | 125 | The four-valued grounding verdict. Mirrors ``ClaimStatus`` across the |
| VerdictReason | 135 | Why a verdict was reached. One code per cascade step, so two steps can |
| Concept | 155 | A normalized clinical concept: a multiset of content tokens. Methods: is_field_level, token_set, overlaps |
| ValueSignature | 181 | A measured value attached to a concept: ``500 mg``, ``13.1 g/dL``. Methods: key, __str__ |
| AssertionUnit | 196 | One polarity-bearing mention extracted from text. |
| EvidenceAssertion | 206 | One assertion carried by authorized evidence. |
| ClaimAssertion | 219 | One polarity-bearing unit of a claimed fact. |
| TextAnalysis | 230 | What the bounded grammar could and could not extract from one text. |
| FactClassification | 243 | The verdict plus the cascade step that produced it. Methods: is_supported |
| _normalize | 268 | Casefold and unify separators/spacing without deleting clinical text. |
| _split_tokens | 277 |  |
| _has_ambiguous_numeric_token | 287 | Refuse numeric-looking forms outside the shared grammar before splitting sentences. |
| _content_tokens | 302 |  |
| _concept | 318 |  |
| _phrase_tokens | 323 |  |
| _cue_at | 353 | Longest cue match beginning at ``index``. Pseudo-negations are refused. |
| _is_pseudo_negation | 365 |  |
| _is_trigger | 370 |  |
| _extract_values | 374 | Split concept tokens from every value signature in the token run. |
| _sentence_runs | 423 | Split outside quoted spans, never on a decimal point. |
| _temporal_scope | 450 | Refuse conflicting markers rather than infer local temporal associations. |
| _is_directive | 458 | Refuse command clauses before extracting any embedded clinical cue. |
| _scopes | 496 | Split one sentence's tokens into ``(polarity, noun phrases, parsed)``. |
| _noun_phrases | 539 | Split a complement at coordinators into separate noun phrases. |
| _absent_states | 552 | Lexicalised absent-states: ``afebrile`` denies both ``fever`` and ``febrile``. |
| _drop_pseudo_negations | 573 | Remove pseudo-negation phrases so they never negate their complement. |
| _unparsed_concepts | 591 | Concepts inside text the grammar refused, split at cue boundaries. |
| analyze_text | 620 | Extract assertions from text with the bounded grammar. |
| ParsedSourceRef | 775 | A source reference decomposed into clinical identifiers. |
| intake_source_ref | 783 |  |
| document_source_ref | 787 |  |
| encounter_reason_source_ref | 791 |  |
| patient_source_ref | 795 |  |
| parse_source_ref | 799 | Decompose a reference produced by the helpers above. |
| FactEvidence | 826 | Everything a claim may be checked against, indexed once per case. Methods: from_history, from_records, from_text |
| _claim_field | 1036 |  |
| analyze_claim | 1045 | Analyze a claimed fact's value with the same grammar as the evidence. |
| _field_compatible | 1077 | A structured assertion matches only its own field; free text matches any. |
| _same_concept | 1085 | Concept identity: token-multiset equality after alias canonicalization. |
| _relation | 1100 | Concept relation over the full authorized text, unparsed regions included. |
| _candidates | 1138 | Assertions that speak to this claim unit, including field-level denials. |
| _nested | 1165 | True when one concept's tokens contain the other's. |
| _cluster | 1179 | Assertions that speak about the same thing as this claim unit. |
| _in_conflict | 1211 | Conservative conflict policy: no precedence is applied, ever. |
| _only_unparsed | 1222 | True when the concept exists only inside text the grammar refused. |
| _value_compatible | 1230 |  |
| _classify_unit | 1236 | Steps 5-13 of the normative cascade for one claim unit. |
| classify_fact | 1280 | Classify one claimed fact. Implements the normative cascade exactly. |
| classify_text | 1319 | Check prose with the existing grammar and assertion verdict cascade. |

### backend/app/llm/fake.py

Deterministic LLM stand-in for the default test suite.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| FakeLlmClient | 58 | Scripted completions keyed by prompt version. Never calls a network. Methods: __init__, queue, complete |
| _default_body | 107 |  |

### backend/app/llm/grounding.py

Domain and citation validation for documentation drafts. Enforced in code.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| claim_fingerprint | 58 | Stable identifier for a withheld claim without retaining its text. |
| GroundingReport | 64 | Auditable record of what grounding removed from a draft and why. Methods: withhold, reject_citations, as_dict |
| split_claims | 99 | Split prose into sentences, never on a decimal point or a semicolon. |
| allowed_chunk_ids | 131 |  |
| allowed_patient_source_ids | 139 |  |
| record_fact_corpus | 153 | Flatten authorized record values for grounding checks (not for prompts). |
| ground_documentation_draft | 184 |  |
| _ground_section | 268 |  |
| _ground_prose_section | 287 | Keep each claim that passes its own checks; withhold and report the rest. |
| _ground_judgment_section | 369 | Assessment and plan stay whole: clinical judgment is never salvaged claim by claim. |
| _ensure_soap_sections | 433 |  |
| claimed_fact_is_grounded | 467 | Whether a claimed fact survives grounding. |
| _fact_is_groundable | 478 |  |
| render_draft_content | 482 |  |

### backend/app/llm/json_parse.py

Extract a JSON object from model text. Retries handle parse failures.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| parse_json_object | 14 |  |

### backend/app/llm/observability.py

LLM execution logs without secrets or full patient records.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _usage | 21 | A returned count, or an explicit marker that none was returned. |
| log_llm_success | 27 |  |
| log_llm_failure | 62 | One record per failed attempt. |

### backend/app/llm/output_contract.py

Provider-specific wire contracts; local Pydantic validation stays authoritative.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| groq_response_format | 9 | Use constrained decoding only for explicitly supported Groq GPT-OSS models. |

### backend/app/llm/patient_grounding.py

Deterministic prose support from already-authorized patient record content.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| patient_record_evidence | 29 | Retain explicit field denials inside compound structured entries. |
| record_conflicts | 69 | Structured fields whose authorized entries assert and deny the same thing. |
| PatientRecordGroundingValidator | 92 | Reuse the assertion cascade without trusting model field/provenance labels. Methods: __init__, supports, classify |
| _prose_evidence | 136 |  |
| _select_record | 162 | Bind an allow-listed reference to its actual record, never its label alone. |

### backend/app/llm/prompts.py

Versioned prompt text. Business/authorization rules are enforced in code.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| wrap_data_block | 130 |  |
| wrap_instruction_block | 134 |  |

### backend/app/llm/schemas.py

Pydantic models for LLM structured output (not API response schemas).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| KnowledgeQueryOutput | 12 |  |
| FieldProvenance | 16 |  |
| ClaimedFactField | 26 |  |
| DraftSectionOutput | 36 |  |
| ClaimedFactOutput | 44 |  |
| DocumentationDraftOutput | 50 |  |
| IntakeQuestionProposal | 58 | Wording for an intake question. Application code decides the target |
| IntakeAnswerExtraction | 65 | Facts the patient **explicitly stated**, and nothing else. |
| PreVisitSummaryDraft | 76 | Structured pre-visit summary produced from authorized evidence. |
| DocumentFactExtraction | 91 | Facts **explicitly stated** in one finalized clinical document. |
| ProposalDraft | 102 | Untrusted model output for one Phase 11C clinical proposal. |
| ProposalDraftBatch | 124 | One untrusted generation result: zero or more proposal drafts. |

### backend/app/llm/structured.py

Complete an LLM call, parse JSON, and validate a Pydantic model with retries.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| complete_structured | 34 | At most 3 attempts for timeout, provider, rate-limit, or schema failures. |

### backend/app/llm/types.py

Typed LLM request/response objects. No provider-specific sampling fields.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| LlmUsage | 10 |  |
| LlmRequest | 17 |  |
| LlmResult | 31 |  |

### backend/app/main.py

FastAPI application entrypoint.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| lifespan | 34 | Application-scoped resource lifecycle (Phase 3, spec Sections 10, |
| create_app | 62 | Application factory. |

### backend/app/mcp/client.py

MCP client abstraction.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpToolClient | 30 |  Methods: list_tools, call_tool |
| InProcessMcpClient | 41 | One SDK session per call. The server object is not reused across callers. Methods: __init__, list_tools, call_tool |
| _parse_call_result | 100 |  |
| _from_protocol | 121 |  |
| _plain_arguments | 132 |  |
| _jsonable | 146 |  |

### backend/app/mcp/errors.py

Client-safe MCP error taxonomy.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpErrorCode | 41 |  |
| McpToolError | 64 | Safe failure returned to an MCP caller. Methods: __init__, denied |
| map_exception | 80 | Collapse an internal exception into a client-safe tool error. |
| _sqlstate | 108 |  |

### backend/app/mcp/gateway.py

Synchronous MCP dispatch.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpToolSuccess | 46 |  |
| McpToolFailure | 52 |  |
| McpGateway | 60 |  Methods: __init__, registry, metrics, list_tools, invoke, _fail, _write_failure_audit, _open_session, _apply_timeout, _load_user, _audit, _base_metadata |
| _latency | 357 |  |
| _resource_id | 361 |  |
| _audit_tool_name | 374 |  |

### backend/app/mcp/handlers.py

MCP tool adapters.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpHandlerContext | 51 |  |
| handle_get_patient | 59 |  |
| handle_get_encounter | 76 |  |
| handle_search_patient_encounters | 87 |  |
| handle_get_encounter_records | 110 |  |
| handle_get_clinical_document | 123 |  |
| handle_get_patient_appointments | 154 |  |
| utc_day_start | 185 |  |
| utc_next_day | 189 |  |
| _enforce_result_limit | 193 |  |
| _enforce_encounter_scope | 204 |  |
| _enforce_patient_scope | 211 |  |
| _provenance | 221 |  |
| _encounter_result | 231 |  |
| _records_result | 246 |  |

### backend/app/mcp/identity.py

Trusted MCP caller identity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpCaller | 31 | Authenticated application identity for one MCP call. Methods: for_user, meta |
| parse_caller_meta | 75 | Read identity from application-supplied request metadata. |
| _required_uuid | 109 |  |
| _optional_uuid | 134 |  |
| meta_without_privileges | 145 | Drop privilege claims before identity parsing. Kept for tests and adapters. |

### backend/app/mcp/invocation_audit.py

Audit metadata for one MCP invocation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpInvocationAudit | 37 |  Methods: __init__, requested, succeeded, denied, failed, _write |

### backend/app/mcp/metrics.py

In-process MCP counters.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpMetricsSnapshot | 14 |  |
| McpMetrics | 21 |  Methods: __init__, record, snapshot |

### backend/app/mcp/profiles.py

Closed MCP capability profiles and static tool metadata.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpCapabilityProfile | 18 |  |
| McpToolName | 23 |  |

### backend/app/mcp/registry.py

Closed MCP tool registry.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| McpToolDefinition | 54 |  Methods: input_schema, output_schema |
| McpToolDescriptor | 72 |  |
| McpToolRegistry | 79 |  Methods: __init__, names, get, visible_to |
| build_default_registry | 127 | The only tool set Phase 9 exposes. |
| _definition | 172 |  |

### backend/app/mcp/runtime.py

Process-local MCP composition root.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MediFlowMcpRuntime | 21 |  Methods: __init__, create, gateway, registry, metrics, client |

### backend/app/mcp/schemas.py

Typed MCP tool inputs and outputs.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _StrictModel | 26 |  |
| McpProvenance | 30 | Patient-record provenance. Not a hospital-knowledge citation. Methods: _source_type |
| GetPatientInput | 46 |  |
| PatientToolResult | 50 |  |
| GetEncounterInput | 62 |  |
| EncounterToolResult | 66 |  |
| GetEncounterResult | 76 |  |
| SearchPatientEncountersInput | 81 |  Methods: _date_order |
| EncounterSearchResult | 99 |  |
| GetEncounterRecordsInput | 105 |  |
| IntakeToolResult | 109 |  |
| FinalizedDocumentMetadata | 117 |  |
| AppointmentToolResult | 125 |  |
| EncounterRecordsToolResult | 136 |  |
| GetClinicalDocumentInput | 149 |  |
| ClinicalDocumentToolResult | 153 |  |
| GetPatientAppointmentsInput | 163 |  |
| PatientAppointmentsToolResult | 168 |  |

### backend/app/mcp/server.py

Official MCP SDK server adapter.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| build_sdk_server | 37 | Register list and call handlers on a fresh SDK server. |
| _sdk_tool | 73 |  |
| _call_result | 82 |  |
| _protocol_error | 101 |  |
| _meta_dict | 111 |  |

### backend/app/orchestration/contracts.py

Seam interfaces (spec Section 34) that mock services implement in

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RecordsRetrievalService | 37 |  Methods: retrieve |
| KnowledgeRetrievalService | 41 |  Methods: retrieve |
| DocumentationService | 45 |  Methods: generate |
| WorkflowActionService | 49 |  Methods: execute |

### backend/app/orchestration/graph.py

Composition root for the workflow graph.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| default_knowledge_retrieval_service | 40 |  |
| default_documentation_service | 53 |  |
| GraphFactory | 57 | Builds and compiles the orchestration graph. Methods: __init__, documentation_service, build |

### backend/app/orchestration/identifiers.py

Deterministic mapping between a Phase 2 encounter and its Phase 3

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| compute_workflow_id | 48 | Derive the stable workflow id (== LangGraph thread id) for an |
| thread_config | 56 | Build the LangGraph ``RunnableConfig`` for a given workflow id. |

### backend/app/orchestration/mocks.py

Deterministic, side-effect-free mock implementations of the Phase 3

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MockRecordsRetrievalService | 24 | Phase 3 stand-in retained for isolated Protocol tests. Methods: retrieve |
| MockKnowledgeRetrievalService | 49 | Phase 3 stand-in for the future Knowledge Retrieval Agent. Hybrid Methods: retrieve |
| MockDocumentationService | 67 | Phase 3 stand-in for the future Documentation Agent. LLM-based Methods: generate |
| MockWorkflowActionService | 93 | Phase 3 stand-in for the future Workflow Action Agent. Real Methods: execute |

### backend/app/orchestration/nodes.py

LangGraph node functions (spec Section 33: nodes stay thin).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| intake_node | 59 | Validate that the intake record referenced at workflow-start time |
| route_after_intake | 86 | Conditional edge: an intake validation failure ends the workflow |
| build_records_retrieval_node | 95 | Factory for the Records Retrieval node (Phase 4 — real PostgreSQL). |
| build_knowledge_retrieval_node | 109 | Factory for the Knowledge Retrieval node (Phase 6 — LLM + Hybrid RAG). |
| build_documentation_node | 120 | Factory for the Documentation node (Phase 6 — LLM structured draft). |
| human_review_node | 139 | Pause the graph for human review via a genuine LangGraph interrupt |
| route_after_human_review | 175 | Conditional edge (spec Section 14): REJECT terminates the graph; |
| build_workflow_action_node | 186 | Factory for the Workflow Action node. |

### backend/app/orchestration/runtime.py

Process-scoped LangGraph runtime (spec Sections 9, 10, 53).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _to_psycopg_dsn | 56 | Translate MediFlow's SQLAlchemy URL (``postgresql+psycopg://...``) |
| GraphRuntime | 65 | Application-scoped LangGraph infrastructure: connection pool, Methods: __init__, for_session, _transaction_graph, create, database_ready, close, start, _discard_thread, resume, update_state, regenerate_documentation, get_state |

### backend/app/orchestration/state.py

Typed LangGraph orchestration state for the workflow graph.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| WorkflowStage | 22 | Stable, descriptive stage identifiers (spec Section 11). These are |
| ReviewDecision | 37 | The only two decisions a human reviewer may return (spec Section |
| PatientContext | 46 | Encounter-authorized demographic fields only — no contact details, |
| EncounterContext | 57 | Authorized encounter metadata. ``created_by_id`` / ``updated_at`` |
| IntakeContext | 69 | The single intake record the workflow was started against. |
| ClinicalDocumentContext | 84 | Metadata-only view of a finalized clinical document. |
| AppointmentContext | 99 | Appointments belonging to the authorized encounter only. |
| SourceRecordMetadata | 115 | Citation-foundation metadata: where a retrieved record originated. |
| RecordsRetrievalResult | 127 | Phase 4 Records Retrieval contract. |
| KnowledgePassageState | 149 | Citation-ready knowledge passage stored in graph state (Phase 5 fields). |
| KnowledgeRetrievalResult | 174 | Knowledge Retrieval Agent result (Phase 6). Mock implementations set |
| DocumentationSectionState | 188 |  |
| DocumentationClaimState | 196 |  |
| GroundingReportState | 202 | Claims withheld by claim-level grounding, rejected citations and record conflicts. |
| DocumentationResult | 210 | Documentation Agent structured draft (Phase 6). Lives in LangGraph |
| WorkflowActionResult | 231 | Result stored by the graph's workflow-action node. |
| HumanReviewRequest | 246 | JSON-serializable interrupt payload (spec Section 12.5). Contains |
| WorkflowState | 258 | Strongly typed orchestration state threaded through every node. |

### backend/app/provision_admin.py

Provision an administrator using trusted local operator/database access.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 20 |  |

### backend/app/rag/chunking.py

Deterministic semantic-aware markdown chunking.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| chunk_document | 35 |  |
| _split_sections | 63 |  |
| _blocks_from_section | 82 |  |
| _pack_units | 104 |  |
| _render_chunk | 148 |  |
| _trailing_overlap | 153 |  |
| _split_oversized | 162 |  |
| _hard_split | 179 |  |
| _merge_tiny | 188 |  |

### backend/app/rag/cli.py

CLI for knowledge index init, ingest, retrieve, and evaluation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 33 |  |
| _print_chunks | 133 |  |
| _evaluate | 151 |  |

### backend/app/rag/contracts.py

Substitution boundaries for Phase 5 retrieval components.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EmbeddingClient | 15 |  Methods: embed_documents, embed_query |
| RerankerClient | 24 |  Methods: rerank |
| SemanticIndex | 30 |  Methods: upsert, delete_document_version, search, count, health, ensure_ready, recreate |
| LexicalIndex | 52 |  Methods: upsert, delete_document_version, search, count, health, ensure_ready, recreate |

### backend/app/rag/embeddings.py

Embedding adapter. Model loading is lazy so Phase 1-4 tests stay fast.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SentenceTransformerEmbeddingService | 16 | Local sentence-transformers embedding client. Methods: __init__, embed_documents, embed_query, _load, _validate_matrix, _validate_vector |
| HashEmbeddingService | 91 | Deterministic bag-of-words dense vectors for tests. Methods: __init__, embed_documents, embed_query |
| _tokenize | 112 |  |
| _stable_bucket | 118 |  |
| _l2_normalize | 123 |  |

### backend/app/rag/evaluation.py

Reproducible retrieval metrics: Precision@K, Recall@K, MRR@K.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| QueryMetrics | 10 |  |
| StrategyMetrics | 22 |  |
| precision_at_k | 31 |  |
| recall_at_k | 39 |  |
| mrr_at_k | 47 |  |
| evaluate_ranked_lists | 54 | rows: (query_id, retrieved_chunk_ids, relevant_chunk_ids). |

### backend/app/rag/filters.py

Application-side metadata filter validation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| filters_from_mapping | 17 |  |
| _optional_str | 40 |  |
| _optional_tags | 53 |  |

### backend/app/rag/fusion.py

Reciprocal Rank Fusion (RRF) over heterogeneous retrievers.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| reciprocal_rank_fusion | 18 | Merge ranked candidate lists. |

### backend/app/rag/hybrid.py

Hybrid retrieval: semantic + BM25 -> RRF -> optional rerank -> top-K.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| HybridRetriever | 38 |  Methods: __init__, retrieve |
| _fuse | 147 |  |
| _apply_rerank | 182 |  |
| _to_passage | 206 |  |
| _maybe_float | 233 |  |
| _maybe_int | 239 |  |
| fail_if_backend_unhealthy | 245 |  |

### backend/app/rag/ids.py

Deterministic chunk identifiers.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| make_chunk_id | 14 | Return a UUID5 string stable for the logical chunk triple. |
| qdrant_point_id | 23 | Qdrant accepts UUID point ids; chunk ids are already UUID5 strings. |

### backend/app/rag/infrastructure/elasticsearch_repository.py

Elasticsearch BM25 adapter. Vendor SDK types stay inside this module.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| chunk_to_document | 38 |  |
| chunk_from_document | 57 |  |
| ElasticsearchRepository | 77 |  Methods: __init__, index_name, ensure_ready, recreate, upsert, delete_document_version, search, count, health |
| _to_es_filters | 250 |  |

### backend/app/rag/infrastructure/health.py

Privacy-safe classification of vendor health failures.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| failure_detail | 6 | Expose only authorization versus availability, never vendor response bodies. |

### backend/app/rag/infrastructure/qdrant_repository.py

Qdrant adapter. Vendor SDK types stay inside this module.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| chunk_to_payload | 31 |  |
| chunk_from_payload | 50 |  |
| QdrantRepository | 70 |  Methods: __init__, collection_name, ensure_ready, recreate, upsert, delete_document_version, search, count, health |
| _vector_size | 238 |  |
| _to_qdrant_filter | 246 |  |

### backend/app/rag/ingestion.py

Repeatable ingestion: parse -> chunk -> embed -> upsert both indexes.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| IngestionService | 27 |  Methods: __init__, ingest_corpus, ingest_documents, ingest_chunks, _embed_batches |

### backend/app/rag/models.py

Typed documents, chunks, filters, and retrieval results for Phase 5.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SourceDocument | 15 | A parsed synthetic hospital knowledge document. |
| DocumentChunk | 32 | A provenance-preserving passage derived from a source document. |
| RetrievalFilters | 52 | Application-constructed metadata filters. Never a raw backend DSL. |
| RetrievedCandidate | 63 | A single backend hit before fusion/reranking. |
| RankedPassage | 73 | Citation-ready retrieved passage. Text is copied from the corpus. |
| RetrievalMetadata | 99 |  |
| RetrievalResult | 121 |  |
| IngestionReport | 128 | Outcome of indexing a corpus into both backends. Methods: success |
| BackendHealth | 151 |  |

### backend/app/rag/parsing.py

Parse a controlled markdown corpus from the local filesystem.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| default_corpus_root | 30 | Version-controlled synthetic corpus shipped with the backend. |
| load_corpus | 36 |  |
| parse_source_file | 54 |  |
| parse_source_text | 63 |  |
| _assert_inside_root | 89 |  |
| _relative_posix | 96 |  |
| _parse_frontmatter | 100 |  |
| _require | 120 |  |
| _parse_tags | 129 |  |

### backend/app/rag/query.py

Deterministic query preparation. No LLM rewriting or expansion.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| normalize_query | 13 |  |
| validate_top_k | 28 |  |
| validate_candidate_k | 36 |  |

### backend/app/rag/reranker.py

Local cross-encoder reranker. Isolated from fusion and backends.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CrossEncoderReranker | 13 |  Methods: __init__, rerank, _load |
| _truncate | 48 |  |

### backend/app/rag/retrievers.py

Semantic (Qdrant) and lexical (Elasticsearch BM25) retrievers.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SemanticRetriever | 11 |  Methods: __init__, retrieve |
| LexicalRetriever | 29 |  Methods: __init__, retrieve |

### backend/app/rag/runtime.py

Process-scoped RAG clients (Qdrant, Elasticsearch, embedding, reranker).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RagRuntime | 30 |  Methods: __init__, create, close, health, require_backends, retrieve |

### backend/app/repositories/appointment_repository.py

Data-access operations for the ``Appointment`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| AppointmentRepository | 25 | Repository for ``Appointment`` persistence operations. Methods: __init__, get_by_id, get_by_action_execution_id, link_action_execution, find_overlapping, create, update_status, exists_appointment_for_patient, list_for_encounter, list_paginated |

### backend/app/repositories/audit_event_repository.py

Data-access operations for the ``AuditEvent`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| AuditEventRepository | 20 | Repository for ``AuditEvent`` persistence operations (append-only). Methods: __init__, create, get_by_id, list_paginated |

### backend/app/repositories/clinical_document_repository.py

Data-access operations for the ``ClinicalDocument`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ClinicalDocumentMetadataRow | 23 | Column-restricted finalized-document projection (no ``content``). |
| ClinicalDocumentRepository | 33 | Repository for ``ClinicalDocument`` persistence operations. Methods: __init__, get_by_id, get_for_encounter, create, update_content, apply_transition, list_finalized_metadata_for_encounter, list_for_encounter, list_scoped_by_status |

### backend/app/repositories/clinical_proposal_repository.py

Data-access operations for the ``ClinicalProposal`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ClinicalProposalRepository | 21 | Repository for ``ClinicalProposal`` persistence operations. Methods: __init__, get_by_id, create, list_for_patient, list_filtered, apply_status |

### backend/app/repositories/communication_draft_repository.py

Persistence for unsent patient communication drafts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CommunicationDraftRepository | 15 |  Methods: __init__, get_by_id, get_by_action_execution_id, create, list_visible |

### backend/app/repositories/counselling_session_repository.py

Data-access operations for the ``CounsellingSession`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CounsellingSessionRepository | 20 | Repository for ``CounsellingSession`` persistence operations. Methods: __init__, get_by_id, create, update, list_paginated |

### backend/app/repositories/document_revision_repository.py

Data-access operations for immutable ``DocumentRevision`` rows.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DocumentRevisionRepository | 14 | Persistence for workflow documentation revisions. Never commits. Methods: __init__, get_by_id, get_by_workflow_attempt, latest_for_workflow, create, link_clinical_document, list_for_workflow |

### backend/app/repositories/encounter_repository.py

Data-access operations for the ``Encounter`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EncounterRepository | 22 | Repository for ``Encounter`` persistence operations. Methods: __init__, get_by_id, get_by_id_for_doctor, exists_assigned_encounter, create, update_status, list_paginated, list_for_patient |

### backend/app/repositories/idempotency_key_repository.py

Data-access operations for the ``IdempotencyKey`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| IdempotencyKeyRepository | 16 | Repository for ``IdempotencyKey`` persistence operations. Methods: __init__, get, create_placeholder, store_response |

### backend/app/repositories/intake_record_repository.py

Data-access operations for the ``IntakeRecord`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| IntakeRecordRepository | 14 | Repository for ``IntakeRecord`` persistence operations. Methods: __init__, get_by_id, get_by_id_for_encounter, create, update, list_for_encounter |

### backend/app/repositories/invoice_repository.py

Data-access operations for the ``Invoice`` and ``InvoiceLine`` entities.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| InvoiceRepository | 21 | Repository for ``Invoice`` and ``InvoiceLine`` persistence operations. Methods: __init__, get_by_id, create, add_line, recompute_totals, update, list_lines, count_lines, list_paginated |

### backend/app/repositories/medication_record_repository.py

Data-access operations for the ``MedicationRecord`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| MedicationRecordRepository | 20 | Repository for ``MedicationRecord`` persistence operations. Methods: __init__, get_by_id, create, update, list_paginated |

### backend/app/repositories/patient_file_repository.py

Data-access operations for the ``PatientFile`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientFileRepository | 19 | Repository for ``PatientFile`` persistence operations. Methods: __init__, get_by_id, create, delete, list_paginated |

### backend/app/repositories/patient_intake_session_repository.py

Data-access operations for the ``PatientIntakeSession`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientIntakeSessionRepository | 13 | Repository for ``PatientIntakeSession`` persistence operations. Methods: __init__, get_by_id, create, update |

### backend/app/repositories/patient_repository.py

Data-access operations for the ``Patient`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientDemographicRow | 22 | Column-restricted patient projection used by Records Retrieval. |
| PatientRepository | 32 | Repository for ``Patient`` persistence operations. Methods: __init__, get_by_id, acquire_identity_lock, find_identity_candidates, find_confirmed_identity_candidates, get_demographic_by_id, create, update, list_paginated |

### backend/app/repositories/patient_task_repository.py

Persistence for patient tasks created by the action engine.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientTaskRepository | 16 |  Methods: __init__, get_by_id, get_by_action_execution_id, create, list_visible |

### backend/app/repositories/payment_repository.py

Data-access operations for the ``Payment`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PaymentRepository | 20 | Repository for ``Payment`` persistence operations. Methods: __init__, create, sum_for_invoice, list_for_invoice |

### backend/app/repositories/pre_visit_summary_repository.py

Data-access operations for the ``PreVisitSummary`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PreVisitSummaryRepository | 18 | Repository for ``PreVisitSummary`` persistence operations. Methods: __init__, get_by_id, create, list_for_patient, next_version |

### backend/app/repositories/proposal_decision_repository.py

Data-access operations for the ``ProposalDecision`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ProposalDecisionRepository | 21 | Repository for ``ProposalDecision`` persistence operations. Methods: __init__, create, list_for_proposal, get_for_version, latest_for_proposal |

### backend/app/repositories/user_repository.py

Data-access operations for the ``User`` entity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| UserRepository | 20 | Repository for ``User`` persistence operations. Methods: __init__, get_by_id, list_paginated, get_by_email, create |

### backend/app/repositories/workflow_action_execution_repository.py

Persistence for workflow action executions.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| WorkflowActionExecutionRepository | 14 |  Methods: __init__, get_by_natural_key, create, list_for_workflow |

### backend/app/security/jwt.py

JWT access token creation and validation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| TokenPayload | 18 | Decoded, validated JWT claims. Methods: _validate_subject, _validate_role, _validate_numeric_date, _validate_lifetime |
| _numeric_date | 55 | Require the integer NumericDate emitted by our issuer, without coercion. |
| create_access_token | 65 | Create a signed JWT access token for the given user. |
| decode_access_token | 86 | Decode and validate a JWT access token. |

### backend/app/security/password.py

Password hashing.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PasswordPolicyError | 31 | The password cannot be hashed or verified without losing input. |
| encode_password | 38 | Return the exact UTF-8 bytes that bcrypt receives. |
| dummy_password_hash | 64 | Return a valid bcrypt hash for login attempts with no matching account. |
| hash_password | 78 | Hash a plaintext password for storage. Never store the plaintext. |
| verify_password | 91 | Verify a plaintext password against a stored bcrypt hash. |

### backend/app/services/audit_service.py

Audit trail recording.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| AuditService | 36 | Records audit events within the caller's existing transaction. Methods: __init__, record, list_events, _sanitize |

### backend/app/services/clinical_proposal_generator.py

Bounded evidence rendering and LLM proposal generation (Phase 11C-3).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| render_proposal_evidence | 29 | Render authorized evidence as a bounded, delimited DATA payload. |
| _fact_source_id | 89 | A citable identifier for one fact, in the shared source-ref grammar. |
| ClinicalProposalGenerator | 101 | Generates proposal drafts from a bounded, authorized evidence payload. Methods: __init__, prompt_version, generate |

### backend/app/services/communication_draft_service.py

Create and read unsent communication drafts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CommunicationDraftService | 23 |  Methods: __init__, create_from_action, get_draft, list_drafts |

### backend/app/services/document_fact_extractor.py

Document-derived facts (Phase 11B-4).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DocumentFactProposal | 49 | One unverified extraction from a finalized document. |
| DocumentFactExtractor | 67 | Extracts proposals from finalized documents and promotes verified ones. Methods: __init__, propose, promote |
| _claim_field | 149 |  |

### backend/app/services/document_revision_service.py

Application service for workflow documentation revisions.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| DocumentRevisionService | 18 | Create, list, and once-link immutable documentation revisions. Methods: __init__, get_by_id, get_by_workflow_attempt, latest_for_workflow, persist_generated_draft, link_clinical_document, list_for_workflow |
| _structured_payload | 76 |  |

### backend/app/services/file_storage.py

File storage for patient attachments.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| StoredObject | 60 | What ``store`` knows about an object once its bytes are durable. |
| FileStorage | 68 | The operations the application needs from a blob store. Methods: store, iter_chunks, exists, delete |
| sanitize_extension | 105 | Return the display filename's extension in a form safe to store. |
| iter_file_chunks | 115 | Yield ``stream`` in bounded chunks, stopping at end of stream. |
| LocalFileStorage | 125 | ``FileStorage`` on the local filesystem. Methods: __init__, root, ensure_root, store, iter_chunks, exists, delete, clear, _open, _resolve |

### backend/app/services/intake_questioning.py

Progressive questioning (Phase 11A capability 4).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| question_is_safe | 70 | True when a question only asks for information. |
| IntakeFieldPlan | 77 | One piece of information the interview collects. |
| AnswerInterpreter | 110 | Turns a patient's free-text answer into explicitly stated facts. Methods: interpret |
| DeterministicAnswerInterpreter | 116 | Records the answer verbatim. States nothing the patient did not state. Methods: interpret |
| LlmAnswerInterpreter | 123 | Extracts explicitly stated facts from free text. Methods: __init__, interpret |
| FallbackAnswerInterpreter | 157 | Degrades safely: an unavailable LLM never loses the patient's answer. Methods: __init__, interpret |
| QuestionPlanner | 178 | Chooses the next question from structured state alone. Methods: next_question, _is_known, _build, missing_required, is_complete |
| QuestionSelector | 252 | Deterministic by default; the LLM may only refine an already-decided target. Methods: __init__, select, _refine |

### backend/app/services/knowledge_retrieval_agent.py

Phase 6 Knowledge Retrieval Agent.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EmptyKnowledgeRetrievalApplicationService | 32 | Used when no RagRuntime is bound (default pytest graph). Empty ≠ fabricated. Methods: retrieve |
| KnowledgeRetrievalAgent | 71 |  Methods: __init__, retrieve |
| _build_user_prompt | 111 |  |
| _to_state_result | 143 |  |
| _passage_dict | 162 |  |

### backend/app/services/patient_access.py

Shared patient-scoped authorization (Phase 11B).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientAccessService | 42 | Authorization for patient-scoped clinical reads. Methods: __init__, may_read, require_read, has_care_relationship |

### backend/app/services/patient_history_service.py

Returning-patient history retrieval (Phase 11A capability 5).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientHistoryService | 64 | Retrieve authorized, patient-scoped documented history. Methods: __init__, get_history |

### backend/app/services/patient_matching_service.py

Patient matching business logic (Phase 11A capability 1).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| _Comparison | 43 | Evidence for one candidate patient. Internal to the matcher. Methods: strong, demographic_identity, confirmed |
| PatientMatchingService | 62 | Resolve a set of supplied identifiers against existing patients. Methods: __init__, find_confirmed_duplicates, identify, _compare, _candidate |

### backend/app/services/patient_task_service.py

Create and read patient tasks. Creation is only for the action handler.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| PatientTaskService | 24 |  Methods: __init__, create_from_action, get_task, list_tasks, _require_visible |

### backend/app/services/pre_visit_analysis.py

Pure, deterministic analysis over historical facts and intake state.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| semantic_group | 52 | The clinical concept a field name belongs to. |
| _value_key | 62 | Canonical form of a fact value, for "is this the same value?". |
| _claim_source | 74 |  |
| HistoricalFactNormalizer | 84 | Ranks facts and groups those describing the same clinical concept. Methods: normalize, _rank |
| InformationGapAnalyzer | 126 | Derives why each field is absent, deterministically. Methods: analyze |
| SummaryClaimValidator | 212 | Decides which generated claims may be presented as clinical fact. Methods: validate, _refs_for |
| ConflictAnalyzer | 271 | Finds divergent values for one clinical concept. Methods: analyze |

### backend/app/services/pre_visit_summary_generator.py

Pre-visit summary generation (Phase 11B-5).

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| render_evidence_payload | 34 | Render authorized evidence as a bounded DATA payload. |
| PreVisitSummaryGenerator | 85 | Generates the structured summary draft from an authorized evidence payload. Methods: __init__, prompt_version, generate |

### backend/app/services/proposal_validation.py

Deterministic validation and grounding for Phase 11C proposals.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ProposalSafetyError | 118 | The proposal violates the clinical-action boundary. |
| ProposalGrounder | 127 | Decides whether the record supports a proposal. Methods: ground, _is_authorized, _resolve, _fact_cites |
| ResolvedEvidence | 267 |  |
| GroundingResult | 276 |  Methods: is_supported |
| _fact_field | 289 |  |
| ProposalSafetyValidator | 300 | Rejects proposals that would be a clinical action. Methods: validate_kind, validate_action, validate_rationale |

### backend/app/services/reference_validation.py

Cross-entity reference validation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ReferenceValidator | 32 | Validates references from a request payload to existing entities. Methods: __init__, require_encounter_for_patient, require_active_user |

### backend/app/services/regeneration_policy.py

Server-side bound on AI documentation regeneration attempts.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| RegenerationPolicy | 8 | Enforces ``MAX_REGENERATION_ATTEMPTS`` independently of the client. Methods: __init__, max_attempts, ensure_can_regenerate |

### backend/app/services/user_service.py

User directory business logic.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| UserService | 18 | Use cases for reading the user directory. Methods: __init__, list_users |

### backend/app/usage_controls.py

Trusted local operator commands; never an HTTP reconciliation endpoint.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 21 |  |

### backend/app/workflow_actions/approval.py

Authorization gate for executing or inspecting workflow actions.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| ApprovedActionSubject | 34 |  |
| WorkflowActionGate | 43 |  Methods: __init__, authorize_execution, authorize_read, _scoped_encounter, _values |
| _uuid_or_none | 113 |  |

### backend/app/workflow_actions/context.py

Values passed from the application service into a handler.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| FollowUpAppointmentParameters | 14 |  |
| PatientTaskParameters | 21 |  |
| CommunicationDraftParameters | 28 |  |
| WorkflowActionContext | 40 | Authorized, server-derived scope plus the validated parameters. |
| WorkflowActionOutcome | 58 |  |

### backend/app/workflow_actions/dispatcher.py

Closed registry from action type to handler. No domain rules live here.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| WorkflowActionHandler | 13 |  Methods: action_type, execute |
| ActionDispatcher | 20 | Map a known action type to its handler and invoke it. Methods: __init__, dispatch |

### backend/app/workflow_actions/handlers.py

One handler per action type. Each handler performs only its side effect.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| CreateFollowUpAppointmentHandler | 21 |  Methods: __init__, action_type, execute |
| CreatePatientTaskHandler | 57 |  Methods: __init__, action_type, execute |
| GeneratePatientCommunicationDraftHandler | 83 |  Methods: __init__, action_type, execute |

### backend/app/workflow_actions/identity.py

Deterministic identity of one logical workflow action.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| logical_action_idempotency_key | 29 |  |
| advisory_lock_keys | 38 | Two signed 32-bit keys for ``pg_advisory_xact_lock(int, int)``. |
| _json_ready | 52 |  |

### backend/app/workflow_actions/transitions.py

Finite status transitions for a workflow action execution.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| assert_transition | 24 |  |
| apply_status | 31 | Move ``execution`` to ``target`` and maintain the timestamp columns. |

### backend/ci_offline_guard.py

Fail closed on accidental live transports or unplanned skips in offline CI.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| pytest_runtest_logreport | 16 |  |
| pytest_sessionfinish | 21 |  |

### backend/run_offline_tests.py

Run the audited database-free selection and acceptance guards, without local .env files.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 19 |  |

### scripts/audit_installed_dependencies.py

Audit the actual installed graph and reject incomplete third-party coverage.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| name | 15 | Use the packaging specification's distribution-name normalization. |
| main | 20 | Only the first-party editable source is covered by source gates instead. |

### scripts/check_change_contract.py

Validate PR descriptions without executing untrusted event text.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| validate | 26 | Require real content in each review section, not checked empty boxes. |
| main | 42 | Non-PR invocations are explicitly not applicable, not fabricated reviews. |

### scripts/check_pylint_baseline.py

Fail on new Pylint diagnostics, higher complexity or any actual error/fatal.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| normalize | 18 | Ignore line movement, while retaining the function and numeric severity ceiling. |
| compare | 39 | Existing technical debt is explicit; no score threshold can hide a new defect. |
| main | 63 | Execute the real installed analyzer and retain its original structured output. |

### scripts/ci_results.py

Require a successful result from every mandatory PR gate.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| validate | 13 | Missing, failed, cancelled, skipped and unknown outcomes all block the PR. |
| main | 25 | Read GitHub's structured needs context, never interpolate it into shell code. |

### scripts/engineering_gates.py

Fail-closed engineering evidence checks shared by local verification and CI.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| validate_junit | 15 | Require executed tests, no failures/errors and no unapproved skips. |
| validate_release | 44 | A missing, failed, skipped or wrong-revision evaluation cannot release. |
| validate_workflow | 71 | Reject privileged PR triggers, floating actions and masked required errors. |
| main | 106 | Return nonzero for missing prerequisites as well as failed assertions. |

### scripts/install_locked_tools.py

Install checksum-verified public verification tools into an owned directory.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| install | 16 | Accept only the reviewed upstream release archive for this platform. |
| main | 43 | Never install system-wide or execute an unverified downloaded script. |

### scripts/sanitize_ci_evidence.py

Remove private service receipts and redact generated test credentials before upload.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| sanitize | 11 | Inspect receipts before removing them; never publish access-bearing receipts. |
| main | 53 | Sanitization failure stops artifact publication. |

### scripts/scan_source_secrets.py

Scan only Git-visible source, retaining redacted findings and a source fingerprint.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| scan | 17 | Never scan or package ignored real environment files, dumps or private audits. |
| main | 104 | Propagate scanner errors as failures, not empty green reports. |

### scripts/security_gates.py

Enforce advisory decisions without hiding findings or treating a scan as remediation.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| findings | 14 | Retain every Trivy severity, including unknown and vendor-unfixed issues. |
| identity | 36 | Bind a decision to the exact advisory, ecosystem, package and installed version. |
| evaluate | 47 | Require real owner acceptance with expiry and an explicitly matching scope. |
| main | 92 | An absent report, approval or new finding cannot yield a green gate. |

### scripts/stage4_ops.py

Operate only the named Stage 4 disposable Compose project; never shared services.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| qdrant_token | 30 | Issue a local collection-scoped grant; operator refresh is required weekly. |
| values | 53 |  |
| compose | 57 |  |
| verify_database_identity | 104 |  |
| request | 127 |  |
| initialize | 152 |  |
| provision_search | 188 |  |
| search_probe | 243 |  |
| vector_request | 254 | Call only the owned local vector service; never print credentials or bodies. |
| provision_vector | 272 | Operator pre-provisions a missing collection; query/ingestion stay scoped. |
| probe | 298 |  |
| offline_tests | 308 |  |
| rag_tests | 316 |  |
| main | 382 |  |

### scripts/test_engineering_gates.py

Exercise evidence gates against failures that must block a release.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| EngineeringEvidenceTests | 14 | Invalid or absent evidence never counts as successful verification. Methods: test_every_mandatory_ci_job_blocks_on_non_success_or_absence, test_test_report_rejects_empty_skipped_failed_and_error_cases, test_release_rejects_missing_or_other_commit_evaluation, test_successful_test_report_preserves_actual_count, test_archival_not_run_requires_an_exact_explicit_policy |

### scripts/test_security_gates.py

Exercise advisory approval boundaries and public evidence redaction.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| SecurityGateTests | 13 | New fixes, severities and production scope invalidate engineering decisions. Methods: test_advisory_decision_is_exact_expiring_and_scope_bound, test_empty_or_wrong_artifact_scan_cannot_pass, test_receipts_and_credential_values_are_not_published |

### scripts/test_stage0_contract.py

Offline regression tests for contract metadata; fixtures never grant real approvals.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| StageZeroContractTests | 16 | Keep artifact acceptance distinct from human/domain authorization. Methods: test_original_score_contract_is_accepted, test_reweighting_and_denominator_substitution_are_rejected, test_empty_approval_groups_cannot_bypass_gate, test_current_partial_owner_approval_does_not_pass_full_gate, test_modified_document_cannot_reuse_unchanged_manifest, test_complete_metadata_is_not_always_rejected_but_stale_evidence_is, test_actual_final_owner_acceptance_passes, test_owner_acceptance_cannot_fabricate_clinical_or_runtime_proof |

### scripts/test_stage1_operator_tools.py

Nondestructive vector provisioning must preserve pre-existing collections.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| VectorProvisioningTests | 11 | Exercise operator and application separation without contacting services. Methods: test_existing_collection_requires_no_mutation, test_missing_collection_is_created_only_by_operator, test_mismatched_existing_collection_is_never_replaced |

### scripts/verify_container_rejection.py

Run real image entrypoints with invalid synthetic production settings.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 12 |  |

### scripts/verify_engineering_failures.py

Prove real quality tools and evidence guards fail on bounded bad inputs.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| NegativeGateRunner | 19 | Retain original failures and require their specific diagnostic, not just an exit. Methods: check, run |
| main | 225 | Return failure if even one expected gate failure cannot be demonstrated. |

### scripts/verify_engineering_images.py

Verify runtime identity and dependency provenance inside the actual built images.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| docker | 12 | Fail on unsuccessful inspection or execution without echoing environments. |
| verify | 19 | Reject root runtimes, unexpected versions, GPU Torch and wrong source labels. |
| main | 61 | Write evidence only after every required identity check passes. |

### scripts/verify_final_image.py

Read-only smoke probes for the final pinned disposable application images.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 12 |  |

### scripts/verify_quality_failures.py

Run deliberate failures in temporary files, without changing tracked source.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| main | 16 |  |

### scripts/verify_stage0_contract.py

Validate Stage 0 traceability, evidence links and original source integrity.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| validate_scoring | 87 | Prevent silent replacement or reweighting of the audit comparison model. |
| validate_manifest | 109 | Reject normative document drift even if an old manifest is left in place. |
| validate_gate | 127 | Check complete gate metadata, never authenticate a human signature. |
| validate_owner_authority | 181 | Check explicit final owner authority without inventing clinical qualifications. |
| validate_rows | 211 | Check the candidate requirement inventory and mandatory row fields. |
| validate_contract | 234 | Validate contract artifacts and compare every preserved source hash. |
| main | 303 | Report a nonzero result for invalid contract or baseline mutation. |

### scripts/verify_stage4_runtime.py

Controlled runtime verification on the Stage 4 disposable project only.

| Symbol | Line | Contract / methods |
| --- | --- | --- |
| api_status | 16 |  |
| wait_status | 26 |  |
| main | 36 |  |
