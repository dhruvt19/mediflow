# 08 — Feature Traceability Matrix

Requirement IDs: FR/NFR from PRGD v2.0 (`docs/stage-0/PRGD_EXTRACT.md`); EXT = shipped extensions. Lifecycle tested: user action → frontend → BFF → API → service → AI/DB → response → rendering. Percentages: I = implementation, E = verified end-to-end in this audit, P = production readiness. Machine-readable: `machine-readable/feature_traceability_matrix.{json,csv}`.

## Functional requirements (detailed)

### FR-001 — Patient intake & structured validation (manual + AI interview)

| Field | Value |
|---|---|
| Expected | Capture typed input, extract structured fields, flag missing mandatory fields, staff confirms, persist, block progression |
| Actual | Manual intake records with validation_status; AI interview (identify → demographics → symptoms → 6 targeted questions → complete) worked live; identity matching detects ambiguity (409); workflow refuses to start without intake. |
| Frontend | components/IntakeForm.tsx, PatientIntakeWorkflow.tsx, ProgressiveQuestion.tsx |
| Backend | services/intake_service.py, patient_intake_service.py, intake_questioning.py |
| Endpoints | /encounters/{id}/intake-records, /patient-intake/* |
| Database | intake_records, patient_intake_sessions |
| AI dependencies | LLM question wording + answer extraction (fallbacks) |
| Test method | Live API (11 provider calls) + legacy DB tests + browser view |
| Result | PASS (interview completed; 1,303-test legacy run includes intake suites) |
| **Status** | **WORKING WITH LIMITATIONS** |
| I / E / P | 90 / 80 / 50 |
| Related issues | AUD-022, AUD-048, AUD-030 |

### FR-002 — Authorized patient record retrieval

| Field | Value |
|---|---|
| Expected | RBAC-filtered history, encounters, reports, meds/allergies; denial audited |
| Actual | Doctor isolation verified (404 non-disclosing); records retrieval agent runs on real Postgres in workflow; denials NOT audited; history rule divergence. |
| Frontend | dashboard/patients/[patientId]/* |
| Backend | services/records_retrieval_service.py, patient_access.py, patient_history_service.py |
| Endpoints | /patients, /encounters, workflow node |
| Database | patients, encounters, intake_records, clinical_documents |
| AI dependencies | none (records retrieval deterministic) |
| Test method | Live API RBAC probes |
| Result | PARTIAL (denial audit missing) |
| **Status** | **WORKING WITH LIMITATIONS** |
| I / E / P | 85 / 70 / 50 |
| Related issues | AUD-007, AUD-024 |

### FR-003 — Hospital knowledge retrieval (Hybrid RAG)

| Field | Value |
|---|---|
| Expected | Semantic + keyword, fusion, rerank, citations; explicit 'no guideline' when none matches |
| Actual | Qdrant + Elasticsearch + RRF + cross-encoder implemented; golden Recall@3 = 1.0, MRR@5 0.90; negatives always evidence_found=true; retrieved passages not cited in drafts. |
| Frontend | components/workflow/WorkflowSection.tsx (source evidence list) |
| Backend | rag/*, services/knowledge_retrieval_agent.py |
| Endpoints | /knowledge/retrieve, workflow knowledge node |
| Database | Qdrant collection, ES index (43 chunks) |
| AI dependencies | bge-small-en-v1.5, ms-marco-MiniLM-L-6-v2, LLM query generation |
| Test method | Live retrieval (known-answer + negative), golden eval k=1/3/5, connected suite 28/28 |
| Result | PARTIAL (negative path fails) |
| **Status** | **WORKING WITH LIMITATIONS** |
| I / E / P | 85 / 65 / 30 |
| Related issues | AUD-003, AUD-002, AUD-021, AUD-027 |

### FR-004 — Clinical document draft generation

| Field | Value |
|---|---|
| Expected | Structured SOAP/consultation/referral drafts, 'AI-Generated Draft — Not Final' label, citations for every claim |
| Actual | Pipeline runs with real gpt-oss-120b; labels present; but stored drafts lose record-supported content, corrupt abbreviations and contain no citations (4/4 live drafts insufficient). |
| Frontend | components/workflow/* |
| Backend | services/documentation_agent.py, llm/grounding.py, llm/fact_assertion.py |
| Endpoints | POST /workflows, GET /workflows/{id} |
| Database | document_revisions, LangGraph checkpoints |
| AI dependencies | LLM (documentation_draft.v2), grounding validators |
| Test method | Live workflows B1/B2/B3 + diagnostic raw-vs-stored comparison + browser |
| Result | FAIL (content quality/integrity) |
| **Status** | **IMPLEMENTED BUT BROKEN** |
| I / E / P | 75 / 25 / 10 |
| Related issues | AUD-001, AUD-002, AUD-005, AUD-020 |

### FR-005 — Human-in-the-loop review & approval

| Field | Value |
|---|---|
| Expected | Inspect sources, edit, approve/reject/regenerate, audited decision; approval → finalized |
| Actual | LangGraph interrupt verified; approve via UI and API; reject+regenerate bounded (max 2) but failed under provider 429; approval creates DRAFTED document, finalize is a separate doctor-only step (admin 403); decisions audited; durable across DB+API restart. |
| Frontend | components/workflow/WorkflowReviewActions.tsx, ClinicalDocumentWorkspace.tsx |
| Backend | services/workflow_orchestration_service.py, clinical_document_service.py |
| Endpoints | /workflows/{id}/resume, /clinical-documents/{id}/submit\|finalize |
| Database | clinical_documents, audit_events, checkpoints |
| AI dependencies | LLM for regeneration |
| Test method | Live API + browser approve + restart durability |
| Result | PASS (semantics differ from PRGD by ADR) |
| **Status** | **WORKING WITH LIMITATIONS** |
| I / E / P | 90 / 80 / 55 |
| Related issues | AUD-005, AUD-015 |

### FR-006 — Follow-up & appointment action proposal

| Field | Value |
|---|---|
| Expected | Validate availability/duplicates/permissions, staff authorizes, execute & confirm; conflict → alternative |
| Actual | Workflow Action API books free slots and creates tasks; conflicting slot rejected (appointment_overlap); no alternative proposed; graph node remains a mock. |
| Frontend | components/workflow/WorkflowActionPanel.tsx |
| Backend | services/workflow_action_service.py, appointment_service.py |
| Endpoints | /workflows/{id}/actions, /appointments |
| Database | appointments (EXCLUDE constraint), patient_tasks |
| AI dependencies | none |
| Test method | Live API B5 + overlap 409 |
| Result | PARTIAL |
| **Status** | **PARTIALLY IMPLEMENTED** |
| I / E / P | 75 / 70 / 50 |
| Related issues | AUD-029, AUD-037 |

### FR-007 — Role-based access control

| Field | Value |
|---|---|
| Expected | Permissions on every screen/record/action; admin cannot approve clinically |
| Actual | Doctor/admin separation verified on audit, users, patients, documents (admin finalize 403); cross-doctor 404; gaps: open registration, admin decides clinical proposals, cross-patient references. |
| Frontend | proxy.ts, lib/session.ts |
| Backend | dependencies/rbac.py, services/* |
| Endpoints | all |
| Database | users |
| AI dependencies | none |
| Test method | Live probes A1/A2/B1/B7 + 199 security acceptance tests |
| Result | PARTIAL |
| **Status** | **WORKING WITH LIMITATIONS** |
| I / E / P | 85 / 80 / 50 |
| Related issues | AUD-006, AUD-015, AUD-013, AUD-014, AUD-024 |

### FR-008 — Comprehensive audit trail

| Field | Value |
|---|---|
| Expected | Every agent execution, retrieval, output, modification, decision, tool call; append-only; same transaction; admin query/filter/export |
| Actual | Mutation + workflow events recorded in-transaction; UPDATE/DELETE blocked by trigger; filters exist; denials, reads, downloads, LLM/retrieval calls missing; no export; wrong from-state; TRUNCATE not blocked. |
| Frontend | dashboard/audit/page.tsx |
| Backend | services/audit_service.py, models/audit_event.py |
| Endpoints | GET /audit-events |
| Database | audit_events (+trigger) |
| AI dependencies | none |
| Test method | Live DB probes + audit queries |
| Result | PARTIAL |
| **Status** | **PARTIALLY IMPLEMENTED** |
| I / E / P | 70 / 60 / 40 |
| Related issues | AUD-007, AUD-039, AUD-050 |

## Extensions

| ID | Feature | Observed | Status | I | E | P | Issues |
|---|---|---|---|---|---|---|---|
| EXT-PAT | Patients CRUD/search | Admin create/search/update verified; SQLi-safe search; XSS rendered inert | FULLY WORKING | 95 | 90 | 65 | AUD-045 |
| EXT-ENC | Encounters lifecycle | Create/assign/status transitions verified; status audit 'from' wrong | WORKING WITH LIMITATIONS | 95 | 90 | 60 | AUD-007 |
| EXT-APPT | Appointments with overlap prevention | Overlap → 409 verified; end<start → 400; foreign encounter accepted | WORKING WITH LIMITATIONS | 90 | 85 | 60 | AUD-013 |
| EXT-DOC | Manual clinical documents & review state machine | Submit/finalize/reject verified; admin finalize denied | FULLY WORKING | 95 | 85 | 60 | AUD-045 |
| EXT-FILES | Patient file attachments | Upload/download/delete verified; size limit 413; nosniff; MZ-as-PDF accepted; downloads unaudited | WORKING WITH LIMITATIONS | 85 | 80 | 45 | AUD-018, AUD-007 |
| EXT-MED | Medication records | Covered by legacy DB tests (pass); not exercised live | NOT VERIFIED | 90 | 60 | 50 | AUD-014 |
| EXT-COUNS | Counselling sessions | Covered by legacy DB tests (pass); timezone default bug (static) | WORKING WITH LIMITATIONS | 90 | 60 | 50 | AUD-032 |
| EXT-BILL | Billing (out of PRGD scope) | Invoice/issue/pay/void verified; void/payment race confirmed | WORKING WITH LIMITATIONS | 90 | 85 | 45 | AUD-012, AUD-037 |
| EXT-PVS | Pre-visit summary (AI) | Generated live (4.2 s); displays dropped/unverifiable claims; read not audited | IMPLEMENTED BUT BROKEN | 80 | 50 | 20 | AUD-010, AUD-007 |
| EXT-PROP | Clinical proposals (AI) + decisions | Generated live; proposer model null; admin can decide | WORKING WITH LIMITATIONS | 80 | 60 | 25 | AUD-015, AUD-042, AUD-049, AUD-051 |
| EXT-KAPI | Knowledge retrieval API | Authenticated retrieval verified; /knowledge/health public | WORKING WITH LIMITATIONS | 90 | 85 | 45 | AUD-003, AUD-028 |
| EXT-MCP | MCP gateway (in-process tools) | Implemented and unit/integration-tested; no production consumer | PARTIALLY IMPLEMENTED | 70 | 40 | 20 | AUD-037 |
| EXT-QUOTA | Usage controls / quotas | Login throttle and AI budgets enforced live; lease leak lockout | IMPLEMENTED BUT BROKEN | 85 | 80 | 20 | AUD-004, AUD-009 |
| EXT-EVAL | AI evaluation harness | Large offline harness; golden retrieval eval executed; model-quality gating weak | PARTIALLY IMPLEMENTED | 75 | 50 | 30 | AUD-023 |
| EXT-REG | Self-service registration | Open unauthenticated doctor registration (should not exist) | IMPLEMENTED BUT BROKEN | 100 | 100 | 0 | AUD-006 |
| EXT-OCR | Uploaded report text extraction / OCR / VLM | Absent: uploads are opaque blobs; corpus is markdown only | NOT IMPLEMENTED | 0 | 0 | 0 | — |

## Non-functional requirements

| ID | Requirement | Observed | Status | I | E | P |
|---|---|---|---|---|---|---|
| NFR-001 | p95 ≤2 s retrieval, ≤8 s draft | Retrieval p95 1.8 s single-user, 12.6 s at 10 concurrent; draft 2.3–38 s (cold start 38 s; warm ~4–7 s) | PARTIAL | 60 | 50 | 25 |
| NFR-002 | ≥500 concurrent encounters | Throughput 0.8 retrievals/s; single process | NOT MET | 20 | 10 | 5 |
| NFR-003 | 99.5% uptime | No HA deployment; readiness can wedge (AUD-004) | NOT IMPLEMENTED | 10 | 0 | 0 |
| NFR-004 | Checkpointed recovery, no data loss | Paused workflow survived DB + API restart and resumed | WORKING WITH LIMITATIONS | 80 | 75 | 45 |
| NFR-005 | TLS 1.2+, AES-256 at rest | Not configured (local HTTP) | NOT IMPLEMENTED | 5 | 0 | 0 |
| NFR-006 | SSO/OIDC + MFA | Local password auth only | NOT IMPLEMENTED | 5 | 0 | 0 |
| NFR-007 | RBAC at API and query layers | Implemented with gaps | WORKING WITH LIMITATIONS | 85 | 80 | 50 |
| NFR-008 | HIPAA-style safeguards | Partial (audit, RBAC); PHI to external LLM; no encryption config | PARTIAL | 40 | 30 | 10 |
| NFR-009 | WCAG 2.1 AA | Labels present; focus/confirmation gaps; no automated a11y testing | PARTIAL | 55 | 30 | 20 |
| NFR-010 | Independently deployable agents | Modular monolith; agents in-process | NOT IMPLEMENTED | 15 | 0 | 0 |
| NFR-011 | Monitoring dashboards | Per-process /metrics only | PARTIAL | 25 | 20 | 5 |
| NFR-012 | Structured centralized logging | JSON logs with correlation ids; messages dropped; not centralized | PARTIAL | 50 | 40 | 15 |
| NFR-013 | RPO ≤15 min / RTO ≤4 h | Manual backup/restore procedures documented; no WAL archiving | PARTIAL | 25 | 15 | 5 |
| NFR-014 | Daily backups + WAL archiving | Not automated | NOT IMPLEMENTED | 15 | 5 | 0 |
| NFR-015 | UI text externalized (i18n prep) | Strings inline | NOT IMPLEMENTED | 5 | 0 | 0 |
| NFR-016 | Latest 2 versions of major browsers | Chromium (built-in pane) only verified | NOT VERIFIED | 70 | 25 | 25 |
| NFR-017 | Tablet ≥768 px | No horizontal overflow at 768 px; nav collapses | WORKING WITH LIMITATIONS | 80 | 70 | 50 |

## Status distribution

| Status | Count |
|---|---|
| WORKING WITH LIMITATIONS | 15 |
| NOT IMPLEMENTED | 7 |
| PARTIAL | 6 |
| IMPLEMENTED BUT BROKEN | 4 |
| PARTIALLY IMPLEMENTED | 4 |
| FULLY WORKING | 2 |
| NOT VERIFIED | 2 |
| NOT MET | 1 |
