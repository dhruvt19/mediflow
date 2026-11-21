# Functional and nonfunctional requirements traceability — S0-RC-1

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](docs/stage-0/SOLE_OWNER_APPROVAL.md).


Status: candidate contract, approvals pending. PRGD v2.0 is Draft for Mentor Review, not a signed approved baseline. All FR-001–FR-008, 12 shipped extension/capability groups and all 17 NFRs are inventoried. No row is marked Verified merely because source/tests exist. Partial = implementation/evidence subset; Missing = specified capability not found; Blocked = environment/approval/evidence prerequisite unavailable; Verified would require all agreed acceptance evidence (none asserted here).

Sources: [PRGD extraction](docs/stage-0/PRGD_EXTRACT.md), [independent audit](reports/independent-audit-2026-11-19/PROJECT_AUDIT_REPORT.md), [historical execution](reports/independent-audit-2026-11-19/TEST_EXECUTION_REPORT.md). Audit results are inherited, not re-executed live results. Fresh offline checks cover overlapping units, not each complete acceptance row. Exact route handlers/line numbers: [route inventory](docs/stage-0/route-inventory.json). Machine-readable matrix: [requirements.json](docs/stage-0/requirements.json). Source locations are repository-relative. Services use repositories/models and migrations under backend/app and backend/alembic/versions; names below refer to actual tables, not a new schema.

For each FR, expected behavior includes every main-flow/acceptance subclause stated below. Prior to numeric scoring, PO/TL/CR must approve these conjunctive rows or explicitly split them into stable atomic IDs and freeze the revised denominator before measurement. PRGD §3.2 benefit metrics (documentation ≤5 minutes, first-pass completeness ≥95%, draft-to-approval median ≤2 minutes, missed follow-up ≤2%, 100% workflow audit, ≥80% favorable CSAT) remain unmeasured product outcomes requiring prospective baseline/UAT definitions; they are not substituted for NFR latency.

Additional normative controls tracked across rows: §20.3 all external tools through gateway (EXT-008 gap), §21.4 superseded corpus retained (FR-003 gap), §22.2 prompt/model provenance and §22.4 held-out regression (FR-004/EXT-009), §22.3 no diagnosis/prescribing and PHI redaction (D04/production P01–P02), §23 rejection escalation (FR-005 gap), §24.5 retention (D04/P15), §25 secret manager/SSO/encryption (NFR-005/006/008), §27.3 synthetic nonproduction data (D03/D04), §29 independent rollback (NFR-010), §32 closure UAT/100% qualifying audit events (FR-008/E09). None is silently waived because the section is outside the numbered FR table.

## FR-001 — Capture verbal/typed/form input; extract/validate mandatory fields, flag ambiguity; staff confirm; persist before progression.
- **Requirement ID:** FR-001
- **Requirement:** Capture verbal/typed/form input; extract/validate mandatory fields, flag ambiguity; staff confirm; persist before progression.
- **Source:** PRGD §7 FR-001 P0169–P0179; §12 US-1.1; §24.5
- **Implementation:** `backend/app/services/intake_service.py`, `backend/app/services/patient_intake_service.py`, `frontend/components/PatientIntakeWorkflow.tsx`
- **API route:** /api/v1/encounters/{encounter_id}/intake-records; /api/v1/patient-intake and session demographics/symptoms/answers/complete/transfer-to-encounter
- **Service:** IntakeService / PatientIntakeService
- **Database impact:** patients, patient_intake_sessions (version), intake_records, encounters, audit_events; explicit transfer separate from complete
- **Actor:** Administrator; AI intake component
- **Authorization:** require_admin interview endpoints; manual endpoint require_any_role plus scoped encounter; state/version validation
- **Test coverage:** `backend/tests/test_intake_records.py`, `backend/tests/test_patient_intake.py`, `backend/tests/test_patient_intake_state_machine.py`, `backend/tests/test_patient_intake_concurrency.py`
- **E2E evidence:** Historical browser manual intake subset and guarded tests; full live interview/transfer NOT_RUN here.
- **Status:** Partial
- **Gap:** Manual required set is chief_complaint only; approve mandatory-field/voice scope and completeness criteria; no demonstrated complete live extraction/confirmation flow.
- **Owner:** PO / TL; CR consulted
- **Decision:** D07 mandatory fields and input scope
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-002 — Retrieve authorized history/encounters/uploads/medications/allergies; consolidated expandable records; deny unauthorized retrieval and audit denial.
- **Requirement ID:** FR-002
- **Requirement:** Retrieve authorized history/encounters/uploads/medications/allergies; consolidated expandable records; deny unauthorized retrieval and audit denial.
- **Source:** PRGD §7 FR-002 P0180–P0190; §17.4; BR-04
- **Implementation:** `backend/app/services/records_retrieval_service.py`, `backend/app/services/patient_history_service.py`, `backend/app/services/patient_access.py`
- **API route:** /api/v1/patients/{patient_id}; /api/v1/encounters/{encounter_id}; /api/v1/patient-intake/{session_id}/history; related patient file/medication routes
- **Service:** RealRecordsRetrievalService / PatientHistoryService
- **Database impact:** patients, encounters, intake_records, clinical_documents, appointments; separate medication_records and patient_files metadata
- **Actor:** Scoped Doctor; admin record views
- **Authorization:** EncounterService scope first; patient views also allow non-cancelled appointment; invisible patient IDs return not-found
- **Test coverage:** `backend/tests/test_records_retrieval_unit.py`, `backend/tests/test_records_retrieval_integration.py`, `backend/tests/test_patient_intake_security.py`
- **E2E evidence:** Historical guarded DB/authorization coverage; broad live source expansion NOT_RUN.
- **Status:** Partial
- **Gap:** Agent retrieval is bounded encounter context, no dedicated retrieval audit (source expressly defers to workflow.started); uploads opaque; reconcile wider relationship policy vs active assignment.
- **Owner:** TL; PO/CR policy
- **Decision:** D01 relationship scope; D07 retrieval events
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-003 — Approved versioned protocols; semantic+keyword retrieval, filters/fusion/rerank, citations; explicit abstention on no relevant protocol.
- **Requirement ID:** FR-003
- **Requirement:** Approved versioned protocols; semantic+keyword retrieval, filters/fusion/rerank, citations; explicit abstention on no relevant protocol.
- **Source:** PRGD §7 FR-003 P0191–P0201; §21
- **Implementation:** `backend/app/rag/hybrid.py`, `backend/app/rag/retrievers.py`, `backend/app/rag/ingestion.py`, `backend/app/services/knowledge_retrieval_agent.py`
- **API route:** /api/v1/knowledge/retrieve; /api/v1/knowledge/health; internal graph knowledge node
- **Service:** KnowledgeRetrievalApplicationService / KnowledgeRetrievalAgent
- **Database impact:** Qdrant chunks + Elasticsearch corpus; provenance/checkpoints/revisions; no cross-index atomic replacement
- **Actor:** Authenticated scoped staff / graph service
- **Authorization:** knowledge endpoint role dependency; corpus filters are not tenant isolation
- **Test coverage:** `backend/tests/test_rag_integration.py`, `backend/tests/test_knowledge_agent_rag_integration.py`, `backend/tests/test_citation_grounding.py`
- **E2E evidence:** Historical real-model 15-query benchmark; out-of-domain evidence_found=true FAIL; no current live rerun.
- **Status:** Partial
- **Gap:** A02 failed replacement loses corpus; A09 model identity; A16 no-match failure; superseded-version retention/parallel behavior not fully accepted.
- **Owner:** TL / Knowledge owner unassigned; CR corpus approval
- **Decision:** D04 corpus/model; A02/A09/A16 remediation
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-004 — Generate SOAP/consultation/referral drafts from context/notes/evidence; visible AI not-final label, citations per clinical claim and confidence/insufficiency.
- **Requirement ID:** FR-004
- **Requirement:** Generate SOAP/consultation/referral drafts from context/notes/evidence; visible AI not-final label, citations per clinical claim and confidence/insufficiency.
- **Source:** PRGD §7 FR-004 P0202–P0212; §§20–22
- **Implementation:** `backend/app/services/documentation_agent.py`, `backend/app/llm/grounding.py`, `backend/app/llm/citation_grounding.py`, `frontend/components/workflow/WorkflowSection.tsx`
- **API route:** /api/v1/workflows POST/GET; internal documentation node; revisions endpoint
- **Service:** DocumentationAgent / WorkflowOrchestrationService
- **Database impact:** document_revisions, graph checkpoints; clinical_documents only on graph acceptance
- **Actor:** Doctor reviewer; scoped initiator
- **Authorization:** workflow start scoped encounter; grounding/output contract; no direct provider write to final records
- **Test coverage:** `backend/tests/test_documentation_agent.py`, `backend/tests/test_claim_level_grounding.py`, `backend/tests/test_workflow_phase6.py`
- **E2E evidence:** Historical real service chain four sections/insufficient; full real-provider browser persistence/review NOT_RUN.
- **Status:** Partial
- **Gap:** Every claim/all document types/label+confidence UI and clinical correctness require CR acceptance; A01/A04 deployment/admission prevent broad live chain claim.
- **Owner:** TL / CR
- **Decision:** D02 labels; D04 provider; clinical UAT
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-005 — Source inspection/edit/approve/reject/regenerate; actor/time/immutable decision; approval-to-finalization semantics.
- **Requirement ID:** FR-005
- **Requirement:** Source inspection/edit/approve/reject/regenerate; actor/time/immutable decision; approval-to-finalization semantics.
- **Source:** PRGD §7 FR-005 P0213–P0223; §§19,23; BR-01
- **Implementation:** `backend/app/services/workflow_orchestration_service.py`, `backend/app/services/clinical_document_service.py`, `backend/app/services/regeneration_policy.py`, `frontend/components/workflow/WorkflowReviewActions.tsx`, `frontend/components/ClinicalDocumentWorkspace.tsx`
- **API route:** /api/v1/workflows/{workflow_id}/resume; /api/v1/clinical-documents/{document_id}/submit|finalize|reject|reopen; PATCH document
- **Service:** WorkflowOrchestrationService / ClinicalDocumentService
- **Database impact:** document_revisions, clinical_documents (version), audit_events + independent checkpoints
- **Actor:** Assigned Doctor approves/regenerates/finalizes; admin can graph-reject
- **Authorization:** require_doctor manual mutations; assigned-doctor graph approve/regenerate; advisory lock/review-round checks
- **Test coverage:** `backend/tests/test_clinical_documents.py`, `backend/tests/test_document_revisions.py`, `backend/tests/test_workflow_phase7.py`, `backend/tests/test_workflow_transaction_faults.py`
- **E2E evidence:** Historical guarded tests; complete clinician live provider journey NOT_RUN.
- **Status:** Partial
- **Gap:** Graph approve creates drafted document, contradicting FR-005 finalized; manual reopen unlimited vs bounded AI regeneration; clinical cancellation/escalation/version-bound action decisions pending.
- **Owner:** CR accountable / TL responsible; PO terminology
- **Decision:** D02 explicit workflow model
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-006 — Post-approval follow-up/appointment proposals; backend permissions/duplicates/availability; staff authorization; execute+confirm; conflicting slot rejected and alternative proposed.
- **Requirement ID:** FR-006
- **Requirement:** Post-approval follow-up/appointment proposals; backend permissions/duplicates/availability; staff authorization; execute+confirm; conflicting slot rejected and alternative proposed.
- **Source:** PRGD §7 FR-006 P0224–P0234; §23; BR-02
- **Implementation:** `backend/app/services/workflow_action_service.py`, `backend/app/workflow_actions/approval.py`, `backend/app/services/appointment_service.py`, `frontend/components/workflow/WorkflowActionPanel.tsx`
- **API route:** /api/v1/workflows/{workflow_id}/actions POST/GET; /api/v1/appointments
- **Service:** WorkflowActionService / ActionDispatcher / AppointmentService
- **Database impact:** workflow_action_executions, appointments, patient_tasks, communication_drafts, audit_events, idempotency_keys
- **Actor:** Assigned Doctor executes workflow actions; admin scheduling via separate API
- **Authorization:** graph approval + matching persisted document; typed allowlist; advisory locks/unique logical identity; no finalized/content version gate
- **Test coverage:** `backend/tests/test_workflow_action_authorization.py`, `backend/tests/test_workflow_action_concurrency.py`, `backend/tests/test_appointments.py`, `backend/tests/test_workflow_action_integration.py`
- **E2E evidence:** Historical local action/overlap/replay tests; real-provider browser explicit action NOT_RUN.
- **Status:** Partial
- **Gap:** Graph action is mock; no demonstrated automatic conflict alternative proposal; real actions are local records; gate permits action before finalization and does not invalidate on content edit.
- **Owner:** TL / CR; PO scope
- **Decision:** D02 finalization and stale approval; D07 alternatives/integrations
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-007 — Two-role API/query/screen/record/action access; deny/log unauthorized actions including admin clinical approval; reconcile four-role draft statement.
- **Requirement ID:** FR-007
- **Requirement:** Two-role API/query/screen/record/action access; deny/log unauthorized actions including admin clinical approval; reconcile four-role draft statement.
- **Source:** PRGD §7 FR-007 P0235–P0245; §5.3 vs §6.3 P0162
- **Implementation:** `backend/app/dependencies/auth.py`, `backend/app/dependencies/rbac.py`, `backend/app/models/enums.py`, `backend/app/services/patient_access.py`, `frontend/lib/session.ts`, `frontend/components/layout/nav.ts`
- **API route:** /api/v1/auth/login|register; /api/v1/users/me; all protected routes
- **Service:** AuthService / role dependencies / scoped services
- **Database impact:** users, encounter/appointment relationships, audit_events
- **Actor:** doctor/admin only
- **Authorization:** JWT signature/expiry + active DB user; role dependency and query/service scope; frontend not authority
- **Test coverage:** `backend/tests/test_auth.py`, `backend/tests/test_jwt_validation.py`, `backend/tests/test_workflow_action_authorization.py`, `backend/tests/test_patient_intake_security.py`
- **E2E evidence:** Historical login/logout/unauth redirect + guarded role tests; complete permission grid NOT_RUN here.
- **Status:** Partial
- **Gap:** Four-role sentence conflicts with two-role normative table; production SSO/MFA missing; verify full denied-event coverage and active-care boundaries.
- **Owner:** PO accountable; TL responsible; CR/Security approval
- **Decision:** D01 no role expansion without approval
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## FR-008 — Capture every agent/retrieval/generation/edit/approval/tool/action/failure; append-only admin filter/query/export; decision/audit atomicity.
- **Requirement ID:** FR-008
- **Requirement:** Capture every agent/retrieval/generation/edit/approval/tool/action/failure; append-only admin filter/query/export; decision/audit atomicity.
- **Source:** PRGD §7 FR-008 P0246–P0256; §§6.3,25.2; BR-03
- **Implementation:** `backend/app/services/audit_service.py`, `backend/app/models/audit_event.py`, `backend/app/api/v1/endpoints/audit_events.py`, `backend/app/mcp/invocation_audit.py`, `backend/alembic/versions/27a2751926f7_create_audit_events_table.py`
- **API route:** /api/v1/audit-events GET; no dedicated export endpoint found
- **Service:** AuditService and domain services / MCP audit
- **Database impact:** audit_events append-only DB trigger; decision/domain same transaction; checkpoint separate
- **Actor:** System writers; Administrator reader
- **Authorization:** require_admin query; no audit mutation endpoint; DB immutability trigger
- **Test coverage:** `backend/tests/test_audit_events.py`, `backend/tests/test_audit_rollback.py`, `backend/tests/test_mcp_audit.py`
- **E2E evidence:** Historical browser patient.created + guarded transaction/immutability tests; complete qualifying-event/export run NOT_RUN.
- **Status:** Partial
- **Gap:** Dedicated records retrieval event deliberately absent; role-denial completeness/export and all-event reconciliation not proven. Append-only trigger alone is not independent tamper-proof storage.
- **Owner:** TL / Security; PO/CR event scope
- **Decision:** D07 event catalogue/export; A11
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-001 — Progressive intake/identity matching and explicit transfer
- **Requirement ID:** EXT-001
- **Requirement:** Progressive intake/identity matching and explicit transfer
- **Source:** docs/phase-11a-patient-intake.md
- **Implementation:** `backend/app/services/patient_intake_service.py`
- **API route:** /api/v1/patient-intake
- **Service:** backend/app/services/patient_intake_service.py
- **Database impact:** patient_intake_sessions, patients, intake_records
- **Actor:** Administrator
- **Authorization:** require_admin + session/version guards
- **Test coverage:** `backend/tests/test_patient_intake.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Live interview/transfer pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-002 — Pre-visit deterministic context and guarded narrative
- **Requirement ID:** EXT-002
- **Requirement:** Pre-visit deterministic context and guarded narrative
- **Source:** frontend/components/pre-visit/PreVisitCopilot.tsx
- **Implementation:** `backend/app/services/pre_visit_summary_service.py`
- **API route:** /api/v1/pre-visit-summaries
- **Service:** backend/app/services/pre_visit_summary_service.py
- **Database impact:** pre_visit_summaries
- **Actor:** Care-related Doctor / admin read as endpoint permits
- **Authorization:** PatientAccessService + endpoint dependency
- **Test coverage:** `backend/tests/test_pre_visit_summary.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Historical degraded UI; real narrative UAT pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-003 — Clinical proposals and immutable clinician decisions
- **Requirement ID:** EXT-003
- **Requirement:** Clinical proposals and immutable clinician decisions
- **Source:** docs/phase-11c-clinical-proposals.md
- **Implementation:** `backend/app/services/clinical_proposal_decision_service.py`
- **API route:** /api/v1/clinical-proposals
- **Service:** backend/app/services/clinical_proposal_decision_service.py
- **Database impact:** clinical_proposals, proposal_decisions
- **Actor:** Admin or care-related Doctor can decide as implemented; clinician-only policy needs approval
- **Authorization:** require_any_role endpoint + PatientAccessService.may_read and optimistic proposal version; no doctor-only decision check found
- **Test coverage:** `backend/tests/test_clinical_proposal_decision.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Proposal decisions only affect proposal projection/audit, not clinical records/actions. Admin can decide via patient visibility; reconcile clinical-review role policy under D01/D07. Full live acceptance pending.
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-004 — Medication history, never prescribing
- **Requirement ID:** EXT-004
- **Requirement:** Medication history, never prescribing
- **Source:** docs/phase-12-patient-record-extensions.md
- **Implementation:** `backend/app/services/medication_record_service.py`
- **API route:** /api/v1/medication-records
- **Service:** backend/app/services/medication_record_service.py
- **Database impact:** medication_records
- **Actor:** Scoped staff per endpoint
- **Authorization:** PatientAccessService + role dependency
- **Test coverage:** `backend/tests/test_medication_records.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Historical guarded tests; full browser UAT pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-005 — Opaque attachment upload/download/delete
- **Requirement ID:** EXT-005
- **Requirement:** Opaque attachment upload/download/delete
- **Source:** docs/phase-12-patient-record-extensions.md
- **Implementation:** `backend/app/services/patient_file_service.py`
- **API route:** /api/v1/patients/{patient_id}/files and patient-files
- **Service:** backend/app/services/patient_file_service.py
- **Database impact:** patient_files + local bytes
- **Actor:** Scoped staff per endpoint
- **Authorization:** PatientAccessService; opaque storage IDs
- **Test coverage:** `backend/tests/test_patient_files.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** A10 deletion DB/bytes failure; browser upload acceptance pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-006 — Invoices/payments local settlement records
- **Requirement ID:** EXT-006
- **Requirement:** Invoices/payments local settlement records
- **Source:** docs/phase-12-patient-record-extensions.md
- **Implementation:** `backend/app/services/billing_service.py`
- **API route:** /api/v1/invoices
- **Service:** backend/app/services/billing_service.py
- **Database impact:** invoices, invoice_lines, payments
- **Actor:** Administrator
- **Authorization:** require_admin billing mutations; scoped reads
- **Test coverage:** `backend/tests/test_billing.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Contradicts PRGD billing exclusion; no gateway/claims
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-007 — Recorded counselling sessions
- **Requirement ID:** EXT-007
- **Requirement:** Recorded counselling sessions
- **Source:** docs/phase-12-patient-record-extensions.md
- **Implementation:** `backend/app/services/counselling_session_service.py`
- **API route:** /api/v1/counselling-sessions
- **Service:** backend/app/services/counselling_session_service.py
- **Database impact:** counselling_sessions
- **Actor:** Scoped staff per endpoint
- **Authorization:** role dependency + patient scope
- **Test coverage:** `backend/tests/test_counselling_sessions.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** No clinical efficacy validation; inclusion approval pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-008 — In-process read-only MCP gateway
- **Requirement ID:** EXT-008
- **Requirement:** In-process read-only MCP gateway
- **Source:** PRGD §20.3 differs from current gateway scope
- **Implementation:** `backend/app/mcp/gateway.py`
- **API route:** internal only; no MCP network API
- **Service:** backend/app/mcp/gateway.py
- **Database impact:** audit_events; domain reads
- **Actor:** Trusted application-resolved actor
- **Authorization:** gateway identity/capability scope, not remote caller metadata auth
- **Test coverage:** `backend/tests/test_mcp_authorization.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Historical gateway tests; remote action requirement not met
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-009 — Offline AI evaluation/regression and golden datasets
- **Requirement ID:** EXT-009
- **Requirement:** Offline AI evaluation/regression and golden datasets
- **Source:** docs/evaluation-metrics.md
- **Implementation:** `backend/app/evaluation`
- **API route:** CLI/internal only
- **Service:** backend/app/evaluation
- **Database impact:** evaluation artifacts; no clinical mutations
- **Actor:** Authorized developer/evaluator
- **Authorization:** offline/live opt-in; artifact paths
- **Test coverage:** `backend/tests/test_evaluation_configuration.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** A15 precision denominator; benchmark not production clinical certification
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-010 — Durable checkpoint/domain reconciliation
- **Requirement ID:** EXT-010
- **Requirement:** Durable checkpoint/domain reconciliation
- **Source:** docs/mf04-workflow-recovery.md
- **Implementation:** `backend/app/services/workflow_orchestration_service.py`
- **API route:** /api/v1/workflows and revisions
- **Service:** backend/app/services/workflow_orchestration_service.py
- **Database impact:** checkpoints, document_revisions, clinical_documents
- **Actor:** Scoped caller/authorized operator
- **Authorization:** identity-protected harness; request locks
- **Test coverage:** `backend/tests/test_workflow_transaction_faults.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Historical fault tests; production fault/restore drill pending
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-011 — Transport idempotency and provider admission controls
- **Requirement ID:** EXT-011
- **Requirement:** Transport idempotency and provider admission controls
- **Source:** docs/mf05-usage-controls.md
- **Implementation:** `backend/app/usage_controls.py`
- **API route:** /api/v1/all protected API/BFF transports
- **Service:** backend/app/usage_controls.py
- **Database impact:** idempotency_keys + local SQLite leases
- **Actor:** Authenticated users / approved operator
- **Authorization:** rate/quota fail closed; replay reauthorization
- **Test coverage:** `backend/tests/test_traffic_controls.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** A01 uncertain leases; distributed admission not verified
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## EXT-012 — Registry, encounters, manual scheduling/task/communication views
- **Requirement ID:** EXT-012
- **Requirement:** Registry, encounters, manual scheduling/task/communication views
- **Source:** README.md Phase 2/8/12; PRGD FR-001/002/006
- **Implementation:** `backend/app/services/encounter_service.py`
- **API route:** /api/v1/patients; encounters; appointments; patient-tasks; communication-drafts
- **Service:** backend/app/services/encounter_service.py
- **Database impact:** patients, encounters, appointments, patient_tasks, communication_drafts
- **Actor:** Admin registry; scoped Doctor care
- **Authorization:** require_admin registry writes; scoped clinical queries
- **Test coverage:** `backend/tests/test_encounters.py`
- **E2E evidence:** Historical implementation/tests only; acceptance workflow not rerun in Stage 0.
- **Status:** Partial
- **Gap:** Historical CRUD subset; no external delivery
- **Owner:** TL responsible; PO inclusion / CR clinical scope
- **Decision:** D07 inclusion; associated D01–D06 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-001 — Retrieval p95 ≤2s; complete draft p95 ≤8s
- **Requirement ID:** NFR-001
- **Requirement:** Retrieval p95 ≤2s; complete draft p95 ≤8s
- **Source:** PRGD §8 NFR-001; linked detailed sections 21–30
- **Implementation:** `backend/app/rag/hybrid.py`, `backend/app/services/documentation_agent.py`, `backend/app/core/observability.py`
- **API route:** /api/v1/knowledge/retrieve; workflows
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Latency instrumentation/test boundary incomplete; no approved load measurement
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-002 — Horizontal agent/search scaling; ≥500 concurrent encounters
- **Requirement ID:** NFR-002
- **Requirement:** Horizontal agent/search scaling; ≥500 concurrent encounters
- **Source:** PRGD §8 NFR-002; linked detailed sections 21–30
- **Implementation:** `backend/app/orchestration/graph.py`, `backend/app/usage_controls.py`
- **API route:** /api/v1/workflows
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Monolith/no independent workers; SQLite admission; no 500 active workload proof
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-003 — 99.5% uptime during hospital operating hours
- **Requirement ID:** NFR-003
- **Requirement:** 99.5% uptime during hospital operating hours
- **Source:** PRGD §8 NFR-003; linked detailed sections 21–30
- **Implementation:** `backend/app/api/v1/endpoints/health.py`, `backend/app/core/observability.py`
- **API route:** /api/v1/health; ready
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** No approved calendar/hosted SLI window/operational evidence
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-004 — Checkpointed retries/recovery without data loss
- **Requirement ID:** NFR-004
- **Requirement:** Checkpointed retries/recovery without data loss
- **Source:** PRGD §8 NFR-004; linked detailed sections 21–30
- **Implementation:** `backend/app/orchestration/runtime.py`, `backend/app/services/workflow_orchestration_service.py`
- **API route:** /api/v1/workflows
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Separate checkpoint/domain transactions; production crash matrix unverified
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-005 — TLS1.2+ transit; AES256 at rest
- **Requirement ID:** NFR-005
- **Requirement:** TLS1.2+ transit; AES256 at rest
- **Source:** PRGD §8 NFR-005; linked detailed sections 21–30
- **Implementation:** `backend/app/core/config.py`, `backend/Dockerfile`
- **API route:** all network/storage
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** Local HTTP/search storage lacks production encryption proof
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-006 — Hospital SSO/OIDC and MFA
- **Requirement ID:** NFR-006
- **Requirement:** Hospital SSO/OIDC and MFA
- **Source:** PRGD §8 NFR-006; linked detailed sections 21–30
- **Implementation:** `backend/app/dependencies/auth.py`, `backend/app/security/jwt.py`
- **API route:** /api/v1/auth/login
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Missing
- **Gap:** Password/JWT exists; hospital federation/MFA implementation not found
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-007 — Fine-grained API/query authorization
- **Requirement ID:** NFR-007
- **Requirement:** Fine-grained API/query authorization
- **Source:** PRGD §8 NFR-007; linked detailed sections 21–30
- **Implementation:** `backend/app/dependencies/rbac.py`, `backend/app/services/patient_access.py`
- **API route:** all protected routes
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Two-role scope; D01 clinical data access policy pending
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-008 — Healthcare safeguards; no formal certification
- **Requirement ID:** NFR-008
- **Requirement:** Healthcare safeguards; no formal certification
- **Source:** PRGD §8 NFR-008; linked detailed sections 21–30
- **Implementation:** `backend/app/core/config.py`, `backend/app/services/audit_service.py`
- **API route:** all data flows
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** Legal/clinical/provider terms and controls review pending; no compliance claim
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-009 — WCAG2.1 AA core workflows
- **Requirement ID:** NFR-009
- **Requirement:** WCAG2.1 AA core workflows
- **Source:** PRGD §8 NFR-009; linked detailed sections 21–30
- **Implementation:** `frontend/app`, `frontend/components`
- **API route:** review/intake UI
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** No comprehensive automated+manual/screen reader audit
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-010 — Each agent independently deployable/versioned
- **Requirement ID:** NFR-010
- **Requirement:** Each agent independently deployable/versioned
- **Source:** PRGD §8 NFR-010; linked detailed sections 21–30
- **Implementation:** `backend/app/orchestration/graph.py`, `backend/Dockerfile`
- **API route:** internal agents
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Missing
- **Gap:** Shared API process/image and no versioned worker contracts; D05 pending
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-011 — Real-time latency/error/queue dashboards
- **Requirement ID:** NFR-011
- **Requirement:** Real-time latency/error/queue dashboards
- **Source:** PRGD §8 NFR-011; linked detailed sections 21–30
- **Implementation:** `backend/app/core/observability.py`, `backend/app/api/v1/endpoints/health.py`
- **API route:** /api/v1/metrics
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Process-local JSON metrics; no central durable agent dashboards/queue
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-012 — Central structured correlated logging
- **Requirement ID:** NFR-012
- **Requirement:** Central structured correlated logging
- **Source:** PRGD §8 NFR-012; linked detailed sections 21–30
- **Implementation:** `backend/app/core/logging.py`, `backend/app/core/observability.py`
- **API route:** all API/agent events
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Structured context exists; central sink/redaction/access/retention unverified
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-013 — RPO≤15m; RTO≤4h PostgreSQL
- **Requirement ID:** NFR-013
- **Requirement:** RPO≤15m; RTO≤4h PostgreSQL
- **Source:** PRGD §8 NFR-013; linked detailed sections 21–30
- **Implementation:** `backend/app/db/safety.py`
- **API route:** operator recovery
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** No production independent PITR/restore drill
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-014 — Daily full backup and continuous WAL
- **Requirement ID:** NFR-014
- **Requirement:** Daily full backup and continuous WAL
- **Source:** PRGD §8 NFR-014; linked detailed sections 21–30
- **Implementation:** `backend/app/db/safety.py`
- **API route:** operator backup
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Missing
- **Gap:** No approved deployed backup/WAL ownership or automation evidence
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-015 — Externalized UI text for future multilingual rollout
- **Requirement ID:** NFR-015
- **Requirement:** Externalized UI text for future multilingual rollout
- **Source:** PRGD §8 NFR-015; linked detailed sections 21–30
- **Implementation:** `frontend/components`, `frontend/app`
- **API route:** UI
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Embedded English strings; full text externalization not implemented/verified
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-016 — Latest two Chrome/Edge/Safari/Firefox majors
- **Requirement ID:** NFR-016
- **Requirement:** Latest two Chrome/Edge/Safari/Firefox majors
- **Source:** PRGD §8 NFR-016; linked detailed sections 21–30
- **Implementation:** `frontend/package.json`
- **API route:** UI
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Blocked
- **Gap:** No approved version snapshot or full OS/browser run
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md

## NFR-017 — Tablet review/intake ≥768px
- **Requirement ID:** NFR-017
- **Requirement:** Tablet review/intake ≥768px
- **Source:** PRGD §8 NFR-017; linked detailed sections 21–30
- **Implementation:** `frontend/app/globals.css`
- **API route:** UI
- **Service:** Cross-cutting; exact components in Implementation
- **Database impact:** Applicable domain/checkpoint/search/files/logs/backup stores
- **Actor:** User/service/operator as control applies
- **Authorization:** Not a new access grant; role/identity/data controls require D01/D03/D04
- **Test coverage:** No acceptance-specific automated evidence catalogued; approve test design under D06.
- **E2E evidence:** NOT_RUN for production acceptance; scoped historical tests do not establish this NFR.
- **Status:** Partial
- **Gap:** Styles exist; keyboard/touch/reflow matrix not verified
- **Owner:** TL responsible; SRE/Security/CR accountable by ownership ledger
- **Decision:** D03/D04/D05/D06/D08 as applicable
- **Evidence:** Static source at preserved baseline; historical independent audit PROJECT_AUDIT_REPORT.md / TEST_EXECUTION_REPORT.md; current checks only as recorded in STAGE_0_VERIFICATION_REPORT.md


## S0-RC-2 contract continuity

All 37 source/test mappings and existing Partial/Missing/Blocked statuses are preserved; they do not become Verified through documentation. [Current dispositions](docs/stage-0/APPROVAL_PACKET.md) retain production requirements and shipped functionality. The 37 rows are coverage, not replacement equal-weight I/E/P scoring. [Scoring continuity](docs/stage-0/SCORING_CONTRACT.md) preserves the original ten weighted categories. No application behavior was changed.
