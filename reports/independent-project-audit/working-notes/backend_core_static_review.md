# Backend core: static code review (independent audit working notes)

- **Scope:** `backend/app/{api,services (non-AI),repositories,models,schemas,db,core,security,dependencies,workflow_actions}`, `backend/app/main.py`, `backend/alembic/**`, `backend/Dockerfile` and `backend/docker-entrypoint.sh`. I skimmed `backend/tests/conftest.py` only for its fixtures.
- **Excluded (covered by the AI/RAG reviewer):** `knowledge_retrieval_agent`, `documentation_agent`, `clinical_proposal_generator`, `intake_questioning`, `pre_visit_analysis` and `pre_visit_summary_service`. Section 1 notes the places where in-scope code calls them.
- **Method:** I read the source and ran read-only grep and git commands. Section 5 also used one AST script, which ran from the scratchpad and wrote nothing into the repository. I did not run tests, servers, Docker or databases.
- **Framework behaviour:** I checked this against the locally installed packages in `backend/.venv`: starlette 1.3.1 and fastapi 0.162.0. The pinned runtime is fastapi 0.162.7 (`constraints-runtime-py312-linux.txt:30`).
- **Models vs migrations:** I delegated this comparison to a sub-reviewer and spot-checked two of its items myself (Section 4).
- **Treatment of documentation:** repository documentation and docstrings were treated as claims. Where a docstring contradicts the code, the finding says so.

Severity key: **P0** critical, **P1** high, **P2** medium, **P3** low.

---

## 1. Module inventory

LOC is physical lines, including docstrings, from `wc -l`.

Status values:
- **complete**: the module implements what it claims.
- **partial**: some claimed behaviour is missing or wrong.
- **stub**: placeholder only.

### 1.1 Entry, wiring, dependencies

| path | purpose | LOC | status | notes |
|---|---|---|---|---|
| app/main.py | App factory and lifespan. Verifies the DB is at the Alembic head, then builds the MCP, RAG and LangGraph runtimes. | 104 | complete | `MediFlowMcpRuntime` is created outside the `ExitStack`, so it has no cleanup. The lifespan runs `PostgresSaver.setup()` DDL, via `GraphRuntime.create`, on every start (BE-24). Middleware order from outermost: correlation-id → CORS → clinical payload limit → traffic limit. |
| app/api/v1/router.py | Mounts the 22 endpoint routers under `/api/v1`. | 58 | complete | Still mounts the Phase-1 demo `protected` router (BE-19). |
| app/api/v1/idempotency_helper.py | `run_idempotent`: wraps mutations in `IdempotencyService`, which owns the single commit. | 39 | complete | `authorize` is mandatory. Issues are in BE-14. |
| app/dependencies/auth.py | `get_current_user`: decodes the JWT, reloads the user from the DB, rejects inactive users. | 46 | complete | Uses the role from the DB, not the role claim in the token. |
| app/dependencies/rbac.py | `require_role`, `require_doctor`, `require_admin`, `require_any_role` | 52 | complete | |
| app/dependencies/db.py | Request-scoped `Session`; closes it, which rolls back uncommitted work. | 24 | complete | The implicit rollback on close is the root cause of BE-02. |
| app/dependencies/idempotency.py | Reads the `Idempotency-Key` header. | 11 | partial | No length or charset validation (BE-09). |
| app/dependencies/orchestration.py | Graph runtime, orchestration service and action service factories. | 37 | complete | |
| app/dependencies/services.py | Service factories. LLM clients are built per request. | 185 | complete | `create_llm_client` runs on every request, including GET routes that never call the LLM. |

### 1.2 API endpoint modules

All are thin and delegate to services. Section 2 has per-route detail.

| path | LOC | status | notes |
|---|---|---|---|
| endpoints/appointments.py | 128 | complete | |
| endpoints/audit_events.py | 51 | complete | Admin only. |
| endpoints/auth.py | 41 | partial | Open self-registration (BE-01). |
| endpoints/billing.py | 205 | complete | Void race is in the service (BE-06). |
| endpoints/clinical_documents.py | 250 | complete | |
| endpoints/clinical_proposals.py | 179 | partial | BE-11, BE-12 |
| endpoints/communication_drafts.py | 43 | complete | Read only; there is no send endpoint. |
| endpoints/counselling_sessions.py | 121 | complete | |
| endpoints/encounters.py | 134 | complete | `GET /{id}/workflow` can write (BE-17). |
| endpoints/health.py | 58 | complete | `/metrics` has no auth (BE-19). |
| endpoints/intake_records.py | 106 | complete | |
| endpoints/knowledge.py | 71 | complete | `/knowledge/health` has no auth and makes outbound calls (BE-19). |
| endpoints/medication_records.py | 117 | complete | |
| endpoints/patient_files.py | 237 | partial | The download is not audited, although its docstring says it is (BE-02). The upload body is parsed before auth (BE-08). |
| endpoints/patient_intake.py | 316 | partial | Access audit on `/history` is lost (BE-02). |
| endpoints/patient_tasks.py | 43 | complete | |
| endpoints/patients.py | 99 | partial | Authorization rule diverges (BE-04). PATCH semantics are wrong (BE-23). |
| endpoints/pre_visit_summaries.py | 121 | partial | Access audit on GET is lost (BE-02). |
| endpoints/protected.py | 30 | stub | Phase-1 RBAC demo pings, still mounted. |
| endpoints/users.py | 46 | partial | There is no user-management API: no deactivate, role change or password reset (BE-01). |
| endpoints/workflow_actions.py | 77 | complete | |
| endpoints/workflows.py | 157 | complete | LLM calls happen inside the request transaction (BE-15). |

### 1.3 Services (non-AI)

| path | purpose | LOC | status | notes |
|---|---|---|---|---|
| auth_service.py | Registration, login, token issue | 88 | complete | Doctor-only public registration (BE-01). Timing is equalised with a dummy hash. |
| user_service.py | Lists the user directory. | 27 | complete | |
| patient_service.py | Patient CRUD | 141 | partial | `get_patient` uses the encounter-only rule (BE-04). `update_patient` cannot clear fields (BE-23). |
| patient_access.py | Shared patient read rule: admin, or doctor with an assigned encounter or a non-cancelled appointment. | 85 | complete | Not used by `PatientService.get_patient` (BE-04). |
| patient_matching_service.py | Deterministic identity matching | 169 | complete | The `regexp_replace` predicates cannot use an index (BE-27). |
| patient_history_service.py | Patient-scoped history: encounters, intakes, finalized documents | 187 | complete | Returns other doctors' encounters (BE-04). N+1 queries (BE-27). |
| patient_intake_service.py | Intake interview state machine. Calls `intake_questioning` (AI) through `QuestionSelector` and `LlmAnswerInterpreter`. | 1066 | partial | Access audit is dropped (BE-02). Abandon is mis-audited and doctors cannot use the flow (BE-25). 886-line class (BE-28). |
| encounter_service.py | Encounter state machine and the `get_scoped_encounter` choke point | 182 | partial | Audit `from` value is wrong (BE-10). No concurrency guard (BE-16). |
| intake_service.py | Manual intake records | 128 | complete | No optimistic concurrency (BE-16). |
| clinical_document_service.py | Document lifecycle with a version guard | 307 | complete | Edits and transitions are allowed on closed encounters (BE-26). |
| document_revision_service.py | Immutable AI draft revisions | 85 | complete | |
| appointment_service.py | Scheduling, overlap handling through an exclusion constraint and a savepoint | 226 | partial | `encounter_id` is not validated (BE-05). |
| audit_service.py | Writes audit rows in the caller's transaction. | 99 | complete | Rejects forbidden keys at the top level only. |
| idempotency_service.py | Key reservation, replay and fingerprinting | 116 | partial | Not caller-scoped and has no retention (BE-14). |
| workflow_orchestration_service.py | LangGraph start, resume, regenerate and read. Calls `documentation_agent` (AI) through `GraphRuntime`. | 963 | partial | LLM runs under an advisory lock and open transaction (BE-15). GET endpoints write (BE-17). 734-line class (BE-28). |
| workflow_action_service.py | Exactly-once execution of approved actions | 456 | complete | Uses an advisory lock, a unique key and savepoints. |
| patient_task_service.py, communication_draft_service.py | Action side-effect rows and scoped reads | 92, 91 | complete | |
| medication_record_service.py | Medication history | 193 | complete | Any related doctor may edit (BE-22). The medication name goes into the audit log (BE-18). |
| patient_file_service.py | File catalogue plus blob store | 217 | partial | Not atomic with the DB commit (BE-07). Download not audited (BE-02). |
| file_storage.py | Local blob store | 240 | complete | Path handling is correct (Verified section). |
| billing_service.py | Invoices and payments | 295 | partial | Void and issue take no row lock (BE-06). |
| counselling_session_service.py | Counselling records | 225 | complete | Only the recorder or an admin may edit. |
| reference_validation.py | Encounter-belongs-to-patient check; active-user check | 79 | complete | Not used by appointments, proposals or pre-visit summaries (BE-05). |
| clinical_proposal_service.py | Proposal generation pipeline. Calls `clinical_proposal_generator` (AI). | 306 | partial | `encounter_limit` is ignored and `encounter_id` is not validated (BE-12, BE-05). |
| clinical_proposal_decision_service.py | Clinician decisions with a version guard | 281 | partial | Admins and non-assigned doctors can decide (BE-11). Uses function-local imports. |
| proposal_validation.py | Deterministic safety and grounding gate for proposals | 340 | complete | Skimmed only; deterministic, no LLM. |
| records_retrieval_service.py | Encounter-scoped records snapshot for graph nodes and MCP | 449 | complete | Authorizes through `get_scoped_encounter` first. |
| pre_visit_summary_generator.py, document_fact_extractor.py | Thin LLM wrappers used by `pre_visit_summary_service` | 110, 153 | complete | Skimmed only (AI-adjacent). |
| knowledge_retrieval_service.py | RAG application facade, synthetic corpus only | 50 | complete | |
| regeneration_policy.py | Bound on regeneration attempts | 20 | complete | |

### 1.4 Repositories (21 files, 2,402 LOC)

All are complete. Every list method is bounded by `limit`/`offset`; the only exception is `InvoiceRepository.list_lines`, which is capped at 200 lines by the schema. Per-file LOC:

| file | LOC |
|---|---|
| appointment | 163 |
| audit_event | 92 |
| clinical_document | 217 |
| clinical_proposal | 163 |
| communication_draft | 82 |
| counselling_session | 107 |
| document_revision | 122 |
| encounter | 137 |
| idempotency_key | 52 |
| intake_record | 83 |
| invoice | 167 |
| medication_record | 107 |
| patient_file | 88 |
| patient_intake_session | 89 |
| patient | 218 |
| patient_task | 77 |
| payment | 78 |
| pre_visit_summary | 90 |
| proposal_decision | 106 |
| user | 76 |
| workflow_action_execution | 78 |

Notes:
- Scoping lives in the services, not the repositories, apart from `get_by_id_for_doctor`, `list_scoped_by_status`, `list_visible` and `get_by_id_for_encounter`.
- `PatientRepository.list_paginated` does not escape LIKE wildcards (`%`, `_`) in user input (BE-27, minor).
- `PreVisitSummaryRepository.next_version` uses MAX+1 with no unique constraint behind it (BE-16).

### 1.5 Models (22 tables, 2,321 LOC)

Complete. The ORM matches the migrations except for the items in Section 4.

- Money is stored as BigInteger minor units. All JSON columns are JSONB and all timestamps are `timestamptz`.
- No foreign key declares `ondelete`.
- 27 foreign-key columns have no index (Section 4).
- `Encounter.patient` uses `lazy="raise"`, which is good: no accidental lazy loads.

### 1.6 Schemas (24 files, about 2,500 LOC)

Complete. Input is bounded throughout:
- `resource_budgets.py` caps the clinical text and intake JSON trees.
- Billing schemas use strict integer bounds.
- `UserCreate` rejects passwords over 72 bytes.

Issues:
- `PatientUpdate` subclasses `PatientCreate`, so PATCH requires every field (BE-23).
- `ClinicalProposalGenerateRequest` documents behaviour the service does not implement (BE-12).
- I skimmed the large `patient_intake`, `pre_visit_summary` and `clinical_proposal` schemas rather than reading them line by line.

### 1.7 db

| path | purpose | LOC | status | notes |
|---|---|---|---|---|
| db/base.py | Declarative base and naming convention | 26 | complete | The convention double-prefixes some explicitly named checks (Section 4). |
| db/session.py | Engine (pool 5 + 10 overflow) and `SessionLocal` | 44 | complete | |
| db/graph_session.py | Context-var binding of the request session for graph nodes | 59 | complete | |
| db/startup.py | Refuses startup unless the DB is at the Alembic head. | 119 | complete | |
| db/safety.py | Blocks schema operations on port 5543 (the evidence database). | 152 | complete | Test-environment logic in the production startup path (BE-24). |

### 1.8 core

| path | purpose | LOC | status | notes |
|---|---|---|---|---|
| core/config.py | Typed settings with production secret validation | 345 | partial | Fails open when `APP_ENV` is unset (BE-13). `llm_api_key` has no `repr=False`. CORS origins are not validated. |
| core/exceptions.py | Error hierarchy and handlers | 930 | complete | Unhandled-error logging drops stack traces (BE-20). The HTTPException handler drops `headers`. |
| core/traffic.py | SQLite-backed quotas and provider leases | 323 | partial | Lease leak permanently blocks AI and `/ready` (BE-03). One fsync'd write per request (BE-27). |
| core/traffic_middleware.py | Per-IP/per-user quotas, login bucket, AI bucket | 114 | partial | `/auth/register` falls in the 300/min API bucket (BE-01). |
| core/payload_limits.py | Byte cap on clinical POST/PUT/PATCH bodies only | 61 | partial | No global body limit (BE-08). |
| core/middleware.py | Correlation-id and request telemetry | 67 | partial | The client-supplied ID is not validated (BE-09). |
| core/logging.py | Allow-list structured JSON formatter; drops messages | 134 | complete | No PHI reaches log output. |
| core/observability.py | In-process counters, `@observed` | 285 | complete | |
| core/validation_errors.py | Redacts credential-like inputs from 422 details | 109 | complete | |
| core/identity_normalization.py | Canonical identity, SQL templates, lock keys | 99 | complete | |
| core/operator_evidence.py | Confines operator evidence paths | 36 | complete | |

### 1.9 security

| path | LOC | status | notes |
|---|---|---|---|
| security/jwt.py | 111 | complete | Algorithm pinned, claims required, integer NumericDates. No `aud`, `iss` or `jti`, and no revocation (BE-21). |
| security/password.py | 106 | complete | bcrypt with 12 rounds. Over-72-byte passwords are rejected, not truncated. Dummy hash for unknown users. |

### 1.10 workflow_actions (6 files, 441 LOC)

Complete.
- `approval.py` is the gate: assigned doctor, workflow approved, and the document belongs to the encounter.
- `handlers.py` runs the three side effects.
- `identity.py` provides the canonical action hash and advisory keys.
- `transitions.py` and `dispatcher.py` complete the package.
- The production graph still wires `MockWorkflowActionService` (`orchestration/graph.py:86`), so a workflow reaching "completed" executes no action. Real actions need the separate `/actions` call. This is documented, but the node is a placeholder.

### 1.11 alembic, Docker

| path | LOC | status | notes |
|---|---|---|---|
| alembic/env.py | 70 | complete | Imports all models. Has no `include_object` filter, so autogenerate would drop the LangGraph tables (Section 4). |
| alembic/versions/*.py (19) | 1,960 | complete | Linear chain with one head, `5a1f8c3b7d29`. Four raw-SQL trigger blocks. Section 4 has the detail. |
| Dockerfile | 61 | complete | Digest-pinned base, non-root uid 10001, no migration on start. `HEALTHCHECK` hits `/ready` (BE-03). |
| docker-entrypoint.sh | 14 | complete | Validates settings and initializes the traffic store once. Single uvicorn worker. |

---

## 2. Endpoint inventory (89 routes)

`any` means `require_any_role` (doctor or admin). Every route not marked "none" goes through `get_current_user`.

**Scoping labels**:
- **ENC** means `EncounterService.get_scoped_encounter`: a doctor needs `assigned_doctor_id = self`, and the response is a non-disclosing 404.
- **PAT** means `PatientAccessService.may_read` or `require_read`: admin, or a doctor with an assigned encounter **or** a non-cancelled appointment with the patient; non-disclosing 404.
- **IDEMP** means the route goes through `run_idempotent`.

| method | path (under `/api/v1`) | handler | auth | scoping | notes |
|---|---|---|---|---|---|
| GET | /health | health.py:52 | none | – | returns `app_env` |
| GET | /ready | health.py:16 | none | – | 503 if any provider lease is expired or uncertain (BE-03) |
| GET | /metrics | health.py:34 | none | – | per-route telemetry exposed (BE-19) |
| POST | /auth/register | auth.py:17 | none | role forced to doctor | 300/min API bucket, bcrypt-12 (BE-01) |
| POST | /auth/login | auth.py:28 | none | – | 10/min per IP |
| GET | /users/me | users.py:21 | authenticated | self | |
| GET | /users | users.py:28 | admin | – | active users only |
| GET | /doctor/ping | protected.py:23 | doctor | – | demo |
| GET | /admin/ping | protected.py:28 | admin | – | demo |
| POST | /patients | patients.py:27 | admin | – | IDEMP, identity advisory lock |
| GET | /patients | patients.py:50 | admin | – | LIKE search, not escaped |
| GET | /patients/{id} | patients.py:68 | any | encounter-only rule (`patient_service.py:97-110`) | **differs from PAT** (BE-04) |
| PATCH | /patients/{id} | patients.py:78 | admin | – | IDEMP; full replace (BE-23) |
| POST | /patient-intake/identify | patient_intake.py:53 | admin | – | audited |
| POST | /patient-intake | patient_intake.py:63 | admin | – | IDEMP |
| GET | /patient-intake/{sid} | patient_intake.py:91 | any | creator or admin (`patient_intake_service.py:940-951`) | doctors in practice get 404 (BE-25) |
| POST | /patient-intake/{sid}/demographics | patient_intake.py:100 | admin | creator or admin | IDEMP |
| POST | /patient-intake/{sid}/symptoms | patient_intake.py:123 | any | creator or admin | IDEMP |
| POST | /patient-intake/{sid}/next-question | patient_intake.py:146 | any | creator or admin | IDEMP, LLM |
| POST | /patient-intake/{sid}/answers | patient_intake.py:168 | any | creator or admin | IDEMP, LLM |
| POST | /patient-intake/{sid}/decline | patient_intake.py:191 | any | creator or admin | IDEMP |
| GET | /patient-intake/{sid}/history | patient_intake.py:216 | any | creator or admin, then PAT | access audit never committed (BE-02) |
| POST | /patient-intake/{sid}/transfer-to-encounter | patient_intake.py:241 | admin | creator or admin, then ENC, then same patient | IDEMP |
| POST | /patient-intake/{sid}/complete | patient_intake.py:275 | any | creator or admin | IDEMP |
| POST | /patient-intake/{sid}/abandon | patient_intake.py:297 | any | creator or admin | IDEMP; audited as "completed" (BE-25) |
| POST | /pre-visit-summaries | pre_visit_summaries.py:41 | any | PAT | IDEMP, LLM; `encounter_id` not validated (BE-05) |
| GET | /pre-visit-summaries/{id} | pre_visit_summaries.py:102 | any | PAT | access audit never committed (BE-02) |
| GET | /pre-visit-summaries?patient_id= | pre_visit_summaries.py:111 | any | PAT | |
| POST | /clinical-proposals | clinical_proposals.py:41 | any | PAT | IDEMP, LLM (BE-05, BE-12) |
| POST | /clinical-proposals/{id}/decision | clinical_proposals.py:88 | any | PAT | admins may decide (BE-11) |
| GET | /clinical-proposals/{id} | clinical_proposals.py:124 | any | PAT | |
| GET | /clinical-proposals/{id}/decisions | clinical_proposals.py:135 | any | PAT | |
| GET | /clinical-proposals?patient_id= | clinical_proposals.py:152 | any | PAT | |
| POST | /encounters | encounters.py:31 | admin | – | IDEMP |
| GET | /encounters | encounters.py:54 | any | a doctor is forced to their own encounters | wasted `joinedload(patient)` |
| GET | /encounters/{id} | encounters.py:79 | any | ENC | |
| GET | /encounters/{id}/workflow | encounters.py:89 | any | ENC | may write and commit (BE-17) |
| PATCH | /encounters/{id}/status | encounters.py:109 | any | ENC | IDEMP; wrong audit `from` (BE-10) |
| POST | /encounters/{eid}/intake-records | intake_records.py:27 | admin | ENC | IDEMP |
| GET | /encounters/{eid}/intake-records | intake_records.py:53 | any | ENC | |
| GET | /encounters/{eid}/intake-records/{iid} | intake_records.py:71 | any | ENC plus parent match | |
| PATCH | /encounters/{eid}/intake-records/{iid} | intake_records.py:82 | admin | ENC plus parent match | IDEMP; no version guard |
| POST | /encounters/{eid}/clinical-documents | clinical_documents.py:42 | doctor | ENC | IDEMP |
| GET | /encounters/{eid}/clinical-documents | clinical_documents.py:70 | any | ENC | |
| GET | /clinical-documents | clinical_documents.py:88 | any | SQL join on `assigned_doctor_id` | review queue |
| GET | /clinical-documents/{id} | clinical_documents.py:117 | any | ENC via parent | |
| PATCH | /clinical-documents/{id} | clinical_documents.py:127 | doctor | ENC via parent | IDEMP, version guard |
| POST | /clinical-documents/{id}/submit | clinical_documents.py:151 | doctor | ENC via parent | IDEMP, version guard |
| POST | /clinical-documents/{id}/finalize | clinical_documents.py:177 | doctor | ENC via parent | IDEMP, version guard; the author can approve their own document (by design) |
| POST | /clinical-documents/{id}/reject | clinical_documents.py:203 | doctor | ENC via parent | IDEMP, version guard |
| POST | /clinical-documents/{id}/reopen | clinical_documents.py:229 | doctor | ENC via parent | IDEMP, version guard |
| POST | /appointments | appointments.py:27 | admin | – | IDEMP; `encounter_id` not validated (BE-05) |
| GET | /appointments | appointments.py:72 | any | a doctor is forced to their own | |
| GET | /appointments/{id} | appointments.py:95 | any | a doctor must be the appointment's doctor | |
| PATCH | /appointments/{id}/status | appointments.py:105 | admin | – | IDEMP |
| GET | /audit-events | audit_events.py:26 | admin | – | `actor_id` filter has no index |
| POST | /workflows | workflows.py:37 | any | ENC | IDEMP; LLM under lock (BE-15) |
| GET | /workflows/{wid} | workflows.py:76 | any | ENC via checkpoint `encounter_id` | takes the advisory lock and may commit (BE-17) |
| GET | /workflows/{wid}/revisions | workflows.py:87 | any | ENC | may commit (BE-17) |
| POST | /workflows/{wid}/resume | workflows.py:110 | any | ENC; approve and regenerate need the assigned doctor | an admin can reject-terminate (BE-11) |
| POST | /workflows/{wid}/actions | workflow_actions.py:34 | any | gate: assigned doctor, approved, document on the encounter | IDEMP plus advisory lock plus unique key |
| GET | /workflows/{wid}/actions | workflow_actions.py:59 | any | ENC via gate | |
| GET | /patient-tasks | patient_tasks.py:19 | any | SQL join on assignment | |
| GET | /patient-tasks/{id} | patient_tasks.py:36 | any | ENC via parent | |
| GET | /communication-drafts | communication_drafts.py:19 | any | SQL join on assignment | |
| GET | /communication-drafts/{id} | communication_drafts.py:36 | any | ENC via parent | |
| GET | /knowledge/health | knowledge.py:35 | none | – | live Qdrant and Elasticsearch probes (BE-19) |
| POST | /knowledge/retrieve | knowledge.py:55 | any | none (synthetic corpus, no PHI) | not in the AI rate bucket |
| POST | /medication-records | medication_records.py:38 | any | PAT plus encounter-of-patient check | IDEMP |
| GET | /medication-records?patient_id= | medication_records.py:63 | any | PAT | |
| GET | /medication-records/{id} | medication_records.py:86 | any | PAT via row | |
| PATCH | /medication-records/{id} | medication_records.py:96 | any | PAT via row | any related doctor may edit (BE-22) |
| POST | /patients/{pid}/files | patient_files.py:56 | any | PAT plus encounter-of-patient check | IDEMP; body parsed before auth (BE-08) |
| GET | /patients/{pid}/files | patient_files.py:113 | any | PAT | |
| GET | /patient-files/{id} | patient_files.py:136 | any | PAT via row | |
| GET | /patient-files/{id}/content | patient_files.py:146 | any | PAT via row | not audited, contrary to its docstring (BE-02) |
| DELETE | /patient-files/{id} | patient_files.py:182 | admin | PAT via row | IDEMP; blob deleted before commit (BE-07) |
| POST | /invoices | billing.py:44 | admin | PAT plus encounter-of-patient check | IDEMP |
| GET | /invoices?patient_id= | billing.py:67 | any | PAT | |
| GET | /invoices/{id} | billing.py:90 | any | PAT via row | |
| GET | /invoices/{id}/lines | billing.py:100 | any | PAT via row | in-memory paging, max 200 lines |
| GET | /invoices/{id}/payments | billing.py:120 | any | PAT via row | |
| POST | /invoices/{id}/issue | billing.py:138 | admin | PAT via row | IDEMP; no row lock |
| POST | /invoices/{id}/void | billing.py:161 | admin | PAT via row | IDEMP; **no row lock** (BE-06) |
| POST | /invoices/{id}/payments | billing.py:184 | admin | PAT via row plus `FOR UPDATE` | IDEMP |
| POST | /counselling-sessions | counselling_sessions.py:40 | any | PAT plus encounter-of-patient check | IDEMP |
| GET | /counselling-sessions?patient_id= | counselling_sessions.py:65 | any | PAT | |
| GET | /counselling-sessions/{id} | counselling_sessions.py:88 | any | PAT via row | |
| PATCH | /counselling-sessions/{id} | counselling_sessions.py:98 | any | PAT, then recorder or admin (403) | IDEMP |

**Coverage check.**
- 83 of the 89 routes carry an auth dependency.
- The 6 public routes are `/health`, `/ready`, `/metrics`, `/knowledge/health`, `/auth/register` and `/auth/login`.
- No route fetches an object by id without a scope check. The id-lookup paths I checked always re-derive scope from the stored row; they never use a request-supplied parent id.
- The authorization *rules* themselves differ between modules (BE-04, BE-11, BE-22).

---

## 3. Findings

### BE-01: Anyone can self-register an immediately active doctor account, and the endpoint escapes the login throttle

- **Severity:** P1
- **Category:** security
- **Where:**
  - `api/v1/endpoints/auth.py:17-25`
  - `services/auth_service.py:35-39`
  - `core/traffic_middleware.py:87-96`
  - `endpoints/users.py` (no deactivate, role or password API)

```python
# auth_service.py:35-39
def register_user(self, payload: UserCreate) -> User:
    if payload.role is not UserRole.DOCTOR:
        raise PermissionDeniedError("Administrator accounts require trusted provisioning.")
    return self._create_user(payload, role=UserRole.DOCTOR)
# traffic_middleware.py:87
login = path.rstrip("/") == "/api/v1/auth/login"
```

- **Why it matters:**
  - Any unauthenticated caller can create an **active** user with the clinical role. There is no invitation, approval, email verification or `is_active=False` default.
  - The trust model depends on admins assigning patients to doctors. The admin's doctor picker (`GET /users?role=doctor`) lists self-registered accounts beside real ones.
  - There is no API to deactivate or re-role a user afterwards.
  - `/auth/register` is in the 300/min API bucket rather than the 10/min login bucket. Each call runs bcrypt with 12 rounds.
- **Failure scenarios:**
  - An attacker registers as "Dr. Jane Smith (Cardiology)" with a look-alike email. An admin assigns encounters to that account, and the attacker gains full read and write on those patients, including AI summaries, files and medications.
  - Separately, about 300 registrations per minute per IP pin a CPU core on bcrypt and grow the users table.
- **Fix:**
  - Remove public registration, or create accounts as `is_active=False` pending admin approval.
  - Add admin user-management endpoints: deactivate, role and reset.
  - Put `/auth/register` in the login bucket.
  - Audit registrations.
- **Confidence:** Confirmed-by-reading.

### BE-02: Read-access audit events are silently discarded, and file downloads are not audited despite the docstring

- **Severity:** P1
- **Category:** security / data-integrity (audit control)
- **Where:**
  - `services/pre_visit_summary_service.py:262-276` (GET `/pre-visit-summaries/{id}`)
  - `services/patient_intake_service.py:644-671` (GET `/patient-intake/{sid}/history`)
  - `api/v1/endpoints/patient_files.py:146-179`
  - `services/patient_file_service.py:139-152`
  - `dependencies/db.py:12-24`

```python
# pre_visit_summary_service.py (inside a GET handler; nothing ever commits)
self._audit.record(actor_id=current_user.id,
    action=AuditAction.PRE_VISIT_SUMMARY_ACCESSED.value, ...)
# patient_files.py:155-169: docstring vs code
"""... the access record must survive the request ... The record is therefore
written and committed before the stream opens ..."""
patient_file, chunks = patient_file_service.open_content(file_id, current_user=current_user)
...
db.commit()          # commits nothing: open_content() writes no audit row
```

- **Why it matters:**
  - `AuditService.record` only flushes.
  - The two GET handlers do not use `run_idempotent` and never commit. `get_db` closes the session, which rolls back, so the `*_ACCESSED` rows are never persisted.
  - The download endpoint does commit, but `open_content` records nothing. `AuditAction.PATIENT_FILE_ACCESSED` is defined and never used.
  - Unused `AuditAction` members: `PATIENT_FILE_ACCESSED`, `CLINICAL_PROPOSAL_ACCESSED`, `PATIENT_ACCESS_DENIED`, `ENCOUNTER_ACCESS_DENIED`, `APPOINTMENT_UPDATED`, `ENCOUNTER_UPDATED` and `PRE_VISIT_SUMMARY_GENERATION_FAILED`.
  - The test harness masks the problem: `tests/conftest.py:286-298` overrides `get_db` with one shared, never-closed session, so a flushed row would appear to persist. No test asserts any `*_ACCESSED` event.
- **Failure scenario:** A doctor downloads a patient's scanned record, or views a pre-visit summary. The admin audit trail shows no read at all, so PHI disclosure cannot be reconstructed.
- **Fix:**
  - Commit access-audit rows explicitly; a dedicated short session is acceptable for reads.
  - Write `PATIENT_FILE_ACCESSED` in `open_content`.
  - Add one test that uses a real session per request and asserts the audit row exists after the request.
- **Confidence:** Confirmed-by-reading.

### BE-03: Provider leases leak, permanently disabling AI features and failing `/ready`

- **Severity:** P1
- **Category:** reliability
- **Where:**
  - `core/traffic.py:200-224` (`reserve_provider`), `:226-231` (`finish_provider`), `:302-304` (`readiness`)
  - `llm/client.py:139-153`
  - `api/v1/endpoints/health.py:29-30`
  - Dockerfile `HEALTHCHECK`

```python
# traffic.py
total = db.execute("SELECT count(*) FROM leases").fetchone()[0]          # counts ALL leases, never expires them
if total >= s.provider_concurrency or owned >= s.provider_user_concurrency:
    raise TrafficRejected()
...
db.execute("UPDATE leases SET uncertain=1 WHERE id=?", (lease,))         # non-terminal outcome
...
return not any(lease["uncertain"] or lease["expired"] for lease in self.status())
# llm/client.py
except httpx.TimeoutException as exc: raise LlmTimeoutError() from exc   # terminal stays False -> uncertain
```

- **Why it matters:**
  - Every HTTP timeout or transport error marks the lease uncertain forever. That includes connect errors, where the request provably never reached the provider.
  - A worker that crashes mid-call leaves its lease in place.
  - Lease expiry is never used to free capacity. Only an operator `reconcile` call with "independent terminal evidence" removes a lease.
  - Defaults are `provider_concurrency=4` and `provider_user_concurrency=2`. With `llm_max_attempts=3`, one request that times out three times leaves three uncertain leases.
- **Failure scenarios:**
  - Two slow Gemini responses beyond 30 seconds, and every workflow start, regeneration, pre-visit summary, proposal and intake question returns 429 for every user until an operator intervenes.
  - `/ready` returns 503 at the same time, so the container healthcheck fails.
- **Fix:**
  - Treat `ConnectError` and request-never-sent as terminal.
  - Exclude expired leases from the concurrency count, or move them to a quarantine budget separate from live concurrency.
  - Decouple readiness from historical lease state.
  - Alert instead of hard-blocking.
- **Confidence:** Confirmed-by-reading. The trigger needs provider timeouts, which tests disable (`traffic_controls_enabled` is None and `is_test` is set).

### BE-04: Two divergent patient-authorization rules, and patient-scoped reads widen encounter scoping

- **Severity:** P2
- **Category:** security (authorization consistency)
- **Where:**
  - `services/patient_service.py:97-110`
  - `services/patient_access.py:50-85`
  - `services/patient_history_service.py:96-155` (`doctor_id=None` at :105)
  - Callers: `clinical_proposal_service.py:134-137`, `pre_visit_summary_service.py:131-140`

```python
# patient_service.get_patient: encounter-only
has_access = self._encounters.exists_assigned_encounter(patient_id=..., doctor_id=current_user.id)
# patient_access.has_care_relationship: encounter OR non-cancelled appointment
return self._encounters.exists_assigned_encounter(...) or self._appointments.exists_appointment_for_patient(...)
# patient_history_service: every encounter of the patient, any doctor
encounters = self._encounters.list_for_patient(patient_id=patient_id, doctor_id=None, ...)
```

- **Why it matters:**
  - A doctor whose only link to a patient is an appointment can list and download that patient's files, medications, invoices and counselling records (PAT). Yet `GET /patients/{id}` returns 404 for the same doctor.
  - Any doctor passing PAT gets the **content of finalized clinical documents and intake fields from encounters assigned to other doctors**, through history, pre-visit summaries and proposal generation. The same doctor receives 404 from `GET /encounters/{other}/clinical-documents`.
  - The stated rule ("doctor sees only encounters where `assigned_doctor_id` = them; patients only via shared encounters") is not what the patient-level modules implement.
  - Access never expires: a completed appointment or encounter from years ago still grants it.
- **Failure scenario:** An admin books a doctor for a 10-minute appointment. That doctor can then generate a pre-visit summary that quotes psychiatric notes from another doctor's encounter, which the encounter API itself would refuse to show.
- **Fix:**
  - Decide one policy and implement it in one place.
  - Make `PatientService.get_patient` use `PatientAccessService`.
  - If cross-encounter reads are intended, document them and audit them (BE-02). If not, pass `doctor_id` into `list_for_patient` for doctors.
- **Confidence:** Confirmed-by-reading.

### BE-05: `encounter_id` cross-references are not validated in appointments, clinical proposals and pre-visit summaries

- **Severity:** P2
- **Category:** data-integrity
- **Where:**
  - `services/appointment_service.py:116-125` (`encounter_id=payload.encounter_id` at :120)
  - `services/clinical_proposal_service.py:184,249` (stored as is)
  - `services/pre_visit_summary_service.py:224-226`

```python
appointment = self._appointments.create(patient_id=payload.patient_id, doctor_id=payload.doctor_id,
                                        encounter_id=payload.encounter_id, ...)
```

- **Why it matters:**
  - The medication, file, billing and counselling services call `ReferenceValidator.require_encounter_for_patient` (`reference_validation.py:39-57`). These three paths do not.
  - An encounter id belonging to a different patient, or assigned to a different doctor, is persisted.
  - A nonexistent id raises an FK `IntegrityError`, which becomes `DatabaseConstraintError` (HTTP 500) or a generic 500.
- **Failure scenario:**
  - An appointment for patient A is linked to patient B's encounter.
  - `RecordsRetrievalService` (`appointment_repository.list_for_encounter`) then surfaces patient A's appointment inside patient B's workflow context and LLM prompt.
  - Proposals and summaries are filed under the wrong encounter.
- **Fix:**
  - Call `require_encounter_for_patient` in all three services.
  - For appointments, also require `encounter.assigned_doctor_id == doctor_id`.
  - Map FK violations to 400.
- **Confidence:** Confirmed-by-reading.

### BE-06: Voiding an invoice races with posting a payment, producing a VOID invoice that carries payments

- **Severity:** P2
- **Category:** data-integrity (financial)
- **Where:**
  - `services/billing_service.py:179-203` (void), `:141-177` (issue), `:219` (only payment locks)
  - `repositories/invoice_repository.py:107-124`

```python
def void_invoice(...):
    invoice = self._get_visible(invoice_id, current_user=current_user)      # plain SELECT, no FOR UPDATE
    if invoice.status not in VOIDABLE_STATUSES or invoice.amount_paid_minor != 0: ...
    updated = self._invoices.update(invoice, status=InvoiceStatus.VOID)     # UPDATE ... WHERE id=:id
```

- **Why it matters:**
  - Under READ COMMITTED, the void reads ISSUED with nothing paid.
  - A concurrent `post_payment` holds `FOR UPDATE`, inserts a payment and sets PARTIALLY_PAID.
  - The void's UPDATE waits for that lock, then overwrites the status with VOID. Only `id` is in the WHERE clause.
  - No CHECK constraint forbids a void invoice with `amount_paid_minor > 0`.
  - This breaks the module's own rule (docstring lines 11-13: "a balance can always be re-derived").
- **Fix:**
  - Use `get_by_id(..., for_update=True)` in void and issue as well.
  - Or add a conditional UPDATE (`WHERE status IN (...) AND amount_paid_minor = 0`), or a CHECK: `status <> 'void' OR amount_paid_minor = 0`.
- **Confidence:** Confirmed-by-reading. The race needs concurrency to trigger.

### BE-07: Patient-file blob operations are not atomic with the DB transaction

- **Severity:** P2
- **Category:** data-integrity
- **Where:** `services/patient_file_service.py:98-120`, `:154-179`

```python
self._storage.delete(patient_file.stored_filename)   # bytes gone now
self._files.delete(patient_file)                      # only flushed; commit happens later in IdempotencyService
```

- **Why it matters:**
  - **Delete:** the docstring says "bytes go first, so a failure leaves the row intact". But the row deletion is not committed until `IdempotencyService.run` commits after the audit and the stored response. If anything after the unlink fails (audit insert, idempotency store, commit, connection loss), the transaction rolls back. The row comes back pointing at deleted bytes, and every later download returns `FileStorageError` (500).
  - **Upload:** the `except Exception` compensation only covers `files.create`. A failure in the audit insert or the commit leaves an orphaned PHI blob on disk that no row references and nothing cleans up.
- **Fix:**
  - Delete: mark the row deleted, commit, then remove the bytes; or use an outbox or after-commit hook.
  - Upload: register an after-rollback hook, or run a periodic orphan sweeper that compares the store with the table.
- **Confidence:** Confirmed-by-reading.

### BE-08: No global request-body limit; multipart uploads and JSON bodies are fully read before authentication

- **Severity:** P2
- **Category:** security (DoS) / reliability
- **Where:**
  - `core/payload_limits.py:79-82` (regex covers only `patient-intake`, `clinical-documents` and `encounters/*/(clinical-documents|intake-records)`)
  - `api/v1/endpoints/patient_files.py:56-76`
  - Framework: `fastapi/routing.py:450-460` (body read before `solve_dependencies` at :511)
  - `starlette/formparsers.py:184,230` (`max_part_size` applies to non-file fields; file parts go to an unbounded `SpooledTemporaryFile`)

```python
# fastapi/routing.py (installed 0.162.0)
if is_body_form:
    body = await request.form()          # <- before auth dependencies are solved
...
solved_result = await solve_dependencies(...)
```

- **Why it matters:**
  - An unauthenticated client can POST a multi-gigabyte multipart body to `/api/v1/patients/<any-uuid>/files`, up to 1,000 file parts. The body is spooled to the container's temp disk before `require_any_role` runs and before `_hash_upload` enforces `file_max_size_bytes`.
  - Any JSON route outside the clinical regex reads the whole body into memory before auth: `/auth/register`, `/patients`, `/invoices`, `/workflows` and others.
  - The traffic limiter counts requests, not bytes. Uvicorn sets no body limit.
- **Fix:**
  - Add an ASGI middleware with a global `Content-Length` cap and a streaming byte cap, using per-route ceilings (about 26 MB for uploads, about 1 MB elsewhere).
  - Reject before parsing.
  - Optionally enforce the limit at a reverse proxy as well.
- **Confidence:** Confirmed-by-reading, against the installed fastapi 0.162.0 and starlette 1.3.1 sources. I did not execute anything.

### BE-09: Client-supplied `X-Correlation-ID` and `Idempotency-Key` are unvalidated, persisted into bounded columns, and trusted as audit context

- **Severity:** P2
- **Category:** reliability / data-integrity
- **Where:**
  - `core/middleware.py:26`
  - `dependencies/idempotency.py:8-11`
  - Columns: `models/clinical_proposal.py:96`, `patient_intake_session.py:61`, `pre_visit_summary.py:73`, `proposal_decision.py:116` (all `String(64)`) and `idempotency_key.py` (`String(255)`)

```python
correlation_id = request.headers.get(CORRELATION_ID_HEADER) or str(uuid.uuid4())
```

- **Why it matters:**
  - A header over 64 characters on POST `/patient-intake`, `/pre-visit-summaries`, `/clinical-proposals` or `/clinical-proposals/{id}/decision` causes `StringDataRightTruncation` (a `DataError`, not an `IntegrityError`). The result is an unhandled 500, after the LLM call has already spent quota.
  - An `Idempotency-Key` over 255 characters fails the same way in `create_placeholder`.
  - The correlation ID is also written into audit metadata and workflow checkpoint state. Any client can make its actions share a correlation ID with another user's request, which defeats forensic tracing.
- **Fix:**
  - Validate both headers: at most 64 or 128 characters, matching `[A-Za-z0-9._:-]`. Otherwise replace the correlation ID with a server UUID and keep the client value separately; reject a bad idempotency key with 400.
- **Confidence:** Confirmed-by-reading.

### BE-10: The encounter status-change audit records the wrong `from` state

- **Severity:** P2
- **Category:** data-integrity (audit)
- **Where:** `services/encounter_service.py:118-125`, `repositories/encounter_repository.py:74-79`

```python
updated = self._encounters.update_status(encounter, new_status)   # mutates and refreshes the SAME object
self._audit.record(..., metadata={"from": encounter.status.value, "to": new_status.value})
```

- **Why it matters:**
  - `update_status` sets `encounter.status = status` and refreshes the instance, so `from` always equals `to`.
  - The audit table is append-only (DB trigger), so wrong rows can never be corrected.
- **Fix:** Capture `previous = encounter.status` before the update.
- **Confidence:** Confirmed-by-reading. No test asserts the `from` value.

### BE-11: Clinical review decisions are open to non-clinicians and non-assigned doctors

- **Severity:** P2
- **Category:** security (authorization)
- **Where:**
  - `services/clinical_proposal_decision_service.py:60-83`
  - `endpoints/clinical_proposals.py:88-121` (`require_any_role`)
  - `services/workflow_orchestration_service.py:355-379` (an admin's REJECT without regenerate reaches `runtime.resume`)

```python
proposal = self._proposals.get_by_id(proposal_id)
if proposal is None or not self._access.may_read(proposal.patient_id, current_user=current_user):
    raise ClinicalProposalNotFoundError()
# no role / assignment check before recording decided_by=current_user.id
```

- **Why it matters:**
  - The module docstring says "The clinician decides". In practice any admin, and any doctor who passes the broad PAT rule (BE-04), can ACCEPT, REJECT or MODIFY an AI clinical proposal.
  - An admin can also terminate a documentation workflow by rejecting it. Workflow *approval* and *regeneration* are correctly restricted to the assigned doctor (`:364-370`, `:446-449`), so the two clinical-decision surfaces are inconsistent.
- **Fix:**
  - Require `UserRole.DOCTOR` for proposal decisions, and require an assigned encounter if `proposal.encounter_id` is set.
  - Decide explicitly whether admin reject-terminate is allowed, and record that decision.
- **Confidence:** Confirmed-by-reading. Whether admin decisions are acceptable is a policy question.

### BE-12: The proposal-generation contract is not implemented: `encounter_limit` is ignored and `encounter_id` does not scope the evidence

- **Severity:** P2
- **Category:** correctness
- **Where:**
  - `schemas/clinical_proposal.py:401-411`
  - `endpoints/clinical_proposals.py:58-64`
  - `services/clinical_proposal_service.py:118-137`

```python
# schema docstring
"""``encounter_id`` scopes the evidence to one encounter; ``encounter_limit`` bounds how much history reaches the model"""
# service
history = self._history.get_history(patient_id, current_user=current_user)   # default 20, whole patient
```

- **Why it matters:**
  - The endpoint never passes `encounter_limit`, and the service never filters by encounter.
  - Clients receive proposals built from up to 20 encounters of whole-patient history, which also includes other doctors' encounters (BE-04), and these proposals are then tagged with the requested `encounter_id`.
- **Fix:** Thread `encounter_limit` through, and either filter history by encounter or remove the claim.
- **Confidence:** Confirmed-by-reading.

### BE-13: Configuration fails open when `APP_ENV` is unset

- **Severity:** P2
- **Category:** security (configuration)
- **Where:** `core/config.py:120,126,130,135-137,243-248,287-288`

```python
app_env: Environment = Environment.DEVELOPMENT
jwt_secret_key: str = Field(default="insecure-development-only-secret", repr=False)
...
if self.app_env not in (Environment.PRODUCTION, Environment.STAGING):
    return self          # all secret checks skipped
```

- **Why it matters:**
  - Only the Docker image sets `APP_ENV=production`. A deployment that forgets the variable (bare uvicorn, another container, a CI preview) silently accepts the public, in-source JWT secret.
  - Anyone who knows a user UUID can then forge tokens. UUIDs appear in API responses such as `created_by_id`, `prescribed_by_id` and `counsellor_id`.
  - `backend_cors_origins` is never validated, even in production: `*` combined with `allow_credentials=True` is accepted.
  - `llm_api_key` (`:167`) lacks the `repr=False` that every other secret has.
- **Fix:**
  - Default to production, or require `APP_ENV` explicitly.
  - Refuse the default JWT secret unless `app_env` is development or test and the host is localhost.
  - Validate CORS origins in staging and production.
  - Add `repr=False` to `llm_api_key`.
- **Confidence:** Confirmed-by-reading.

### BE-14: Idempotency keys are not scoped to the caller and are retained forever with their PHI responses

- **Severity:** P3
- **Category:** security / data-governance
- **Where:**
  - `models/idempotency_key.py:28-35`
  - `services/idempotency_service.py:35-40, 104-116`
  - `repositories/idempotency_key_repository.py:22-27`

```python
UniqueConstraint("idempotency_key", "endpoint", name="uq_idempotency_keys_key_endpoint")
canonical = json.dumps(payload, sort_keys=True, default=str)   # no user id in the fingerprint
```

- **Why it matters:**
  - A second user who presents the same key and payload on the same endpoint gets the first user's stored response. That user's action is never performed or audited under their own name.
  - Exploitability is low, because the `authorize` callback still runs and keys are usually random UUIDs.
  - Stored `response_body` values contain PHI (patients, summaries, proposals) and have no TTL or cleanup.
- **Fix:**
  - Add `actor_id` to the unique key and the fingerprint.
  - Add a retention job, for example 24 to 72 hours.
- **Confidence:** Confirmed-by-reading.

### BE-15: Long LLM calls run inside open DB transactions that hold advisory locks; checkpoint and domain writes are not atomic

- **Severity:** P2
- **Category:** reliability / performance / data-integrity
- **Where:**
  - `services/workflow_orchestration_service.py:158-247` (start), `:310-414` (resume), `:437-566` (regenerate), `:587-606` (lock)
  - `orchestration/runtime.py:13-15,110-118` (checkpointer on an autocommit pool)

- **Why it matters:**
  - **Long transactions:** start, resume and regenerate call the graph or the documentation agent (seconds to minutes, up to 3 attempts × 30 s) while the request transaction is open, holding `pg_advisory_xact_lock` and the idempotency placeholder. `GET /workflows/{id}` takes the same lock, so reads block behind a regeneration.
  - **Connection pressure:** each blocked request holds a pooled connection, and the SQLAlchemy pool allows 15 per process.
  - **Non-atomic writes:** checkpoint writes commit on their own autocommit pool, while domain rows (revision, clinical document, audit events) commit later with the request. If the request rolls back after `runtime.resume`, the checkpoint shows the decision as made but `WORKFLOW_HUMAN_REVIEW_DECIDED` and terminal audit events are lost. The GET-time compensation (`_needs_compensating_persist`) recreates the document but **not the audit**.
- **Fix:**
  - Move LLM work outside the DB transaction: reserve, then generate, then commit in a short transaction with a CAS.
  - Or use an outbox or job.
  - Have the compensation path also emit the missing audit event.
- **Confidence:** Confirmed-by-reading. The design limitation is acknowledged in docstrings; the audit-loss case is my own derivation.

### BE-16: Several mutable aggregates have no optimistic concurrency

- **Severity:** P3
- **Category:** correctness
- **Where:**
  - `encounter_service.transition_status` (`:106-125`)
  - `appointment_service.transition_status`
  - `patient_service.update_patient`
  - `intake_service.update_intake_record`
  - `medication_record_service.update_medication`
  - `counselling_session_service.update_session`
  - `pre_visit_summary_repository.next_version` (`:82-90`; MAX+1 with no unique (patient_id, version))

- **Why it matters:**
  - Each of these is a plain read-modify-write, so concurrent edits are lost. For example, two concurrent encounter transitions (COMPLETED and CANCELLED) can both succeed, and both are audited.
  - Concurrent pre-visit summary generation can produce duplicate version numbers.
  - Clinical documents, intake sessions and proposals do have version guards; these modules do not.
- **Fix:** Add `version` columns and `WHERE version = :v` or `SELECT ... FOR UPDATE`. Add a unique (patient_id, version) for pre-visit summaries.
- **Confidence:** Confirmed-by-reading.

### BE-17: GET endpoints perform writes and commits

- **Severity:** P3
- **Category:** correctness / maintainability
- **Where:** `services/workflow_orchestration_service.py:249-275` (`get_workflow` commits at :272), `:416-435` (`list_revisions` commits at :433). Reached by `GET /workflows/{id}`, `/workflows/{id}/revisions` and `/encounters/{id}/workflow`.
- **Why it matters:**
  - A read can create `DocumentRevision` and `ClinicalDocument` rows, update checkpoint state, and take an advisory lock.
  - Safe-method semantics, caches and retries all assume GET has no side effects. Writes triggered by GETs are also attributed to whoever happens to read first.
- **Fix:** Move compensation into a reconciliation job or into the next mutating call.
- **Confidence:** Confirmed-by-reading.

### BE-18: Free-text clinical content goes into append-only audit metadata

- **Severity:** P3
- **Category:** security / privacy
- **Where:**
  - `services/clinical_document_service.py:296-298` (`rejection_reason`)
  - `services/workflow_orchestration_service.py:389-390` (rejection reason)
  - `services/medication_record_service.py:104-108` (medication `name`)

- **Why it matters:**
  - The audit table is protected by `trg_audit_events_immutable`, which blocks UPDATE and DELETE. PHI written there can never be redacted or erased.
  - Other modules deliberately store only counts and ids, for example "never proposal content" in the decision service.
- **Fix:** Store `reason_present: true` or a hash, and keep the text on the domain row.
- **Confidence:** Confirmed-by-reading.

### BE-19: Unauthenticated operational and demo surfaces

- **Severity:** P3
- **Category:** security (information exposure, DoS)
- **Where:**
  - `endpoints/health.py:34-49` (`/metrics`)
  - `endpoints/knowledge.py:35-52` (`/knowledge/health`)
  - `endpoints/protected.py:23-30`

- **Why it matters:**
  - `/metrics` exposes per-route request counts and failure categories.
  - `/knowledge/health` triggers live network probes to Qdrant and Elasticsearch on every unauthenticated call, limited only by the general 300/min/IP budget, and reveals backend state (`unauthorized`, `index_missing`).
  - The Phase-1 ping endpoints are dead demo code that is still mounted.
- **Fix:** Require admin or an internal network for `/metrics` and `/knowledge/health`, cache the probe result, and remove `protected.py`.
- **Confidence:** Confirmed-by-reading.

### BE-20: Diagnostics: unhandled errors leave no stack trace anywhere, and 401 responses lose `WWW-Authenticate`

- **Severity:** P3
- **Category:** reliability / maintainability
- **Where:**
  - `core/logging.py:29-63` (the formatter emits allow-listed fields only)
  - `core/exceptions.py:903-930`
  - `core/exceptions.py:892-901`

- **Why it matters:**
  - The privacy design is sound, but an unexpected 500 produces only `error_type` and `correlation_id`. No traceback is stored, even in a restricted sink, so production defects cannot be diagnosed.
  - The `StarletteHTTPException` handler drops `exc.headers`, including `WWW-Authenticate: Bearer` from `OAuth2PasswordBearer`.
- **Fix:** Send scrubbed tracebacks to a restricted sink or a local file with limited access, and pass `headers=exc.headers`.
- **Confidence:** Confirmed-by-reading.

### BE-21: Authentication hardening gaps

- **Severity:** P3
- **Category:** security
- **Where:**
  - `security/jwt.py:65-111`
  - `core/traffic_middleware.py:23-40,87-94`
  - `config.py:178` (`traffic_trusted_proxies` defaults to empty)

- **Gaps:**
  - Tokens carry no `aud`, `iss` or `jti`.
  - There is no logout, revocation or refresh. Mitigations: deactivation and role changes take effect immediately because the user is reloaded per request, and tokens live 30 minutes.
  - Login is limited per IP only, with no per-account lockout or backoff, so distributed guessing against one account is unbounded.
  - Behind a reverse proxy without `TRAFFIC_TRUSTED_PROXIES`, every client shares the proxy IP, so the 10/min login bucket becomes global and one script can lock everyone out.
  - Login successes and failures are not audited.
- **Fix:**
  - Add `aud`/`iss`.
  - Add a per-account failure counter.
  - Document or require proxy configuration in production.
  - Audit authentication events.
- **Confidence:** Confirmed-by-reading.

### BE-22: Edit-ownership rules are inconsistent across patient-record modules

- **Severity:** P3
- **Category:** security (authorization consistency)
- **Where:**
  - `counselling_session_service.py` (`_get_editable`: recorder or admin only)
  - `medication_record_service.py:112-152` (any PAT doctor may edit any record)
  - `patient_file_service.py:91` (may attach to any encounter of the patient, including other doctors' encounters)
- **Why it matters:** Corrections to another clinician's medication assertions are allowed with only a "changed" audit entry, while counselling records are protected against exactly that.
- **Fix:** Pick one rule.
- **Confidence:** Confirmed-by-reading.

### BE-23: `PATCH /patients/{id}` is a full replace that cannot clear fields, and updates skip the duplicate check

- **Severity:** P3
- **Category:** correctness
- **Where:**
  - `schemas/patient.py:40-41` (`class PatientUpdate(PatientCreate)`)
  - `repositories/patient_repository.py:186-193` (`if value is not None`)
  - `services/patient_service.py:112-136`

- **Why it matters:**
  - PATCH requires every field.
  - `email` and `address` can never be cleared, because None means "unchanged".
  - The update takes no identity lock and runs no duplicate check, so it can make two records the same person.
  - `create_patient` locks on (last name, DOB, phone), while the duplicate check also matches on email. Two registrations that differ only in phone can race.
- **Fix:** Use a true partial-update schema with `exclude_unset`, and re-run the lock and match on identity changes.
- **Confidence:** Confirmed-by-reading.

### BE-24: Production startup is coupled to test-environment safety logic and needs DDL privileges

- **Severity:** P3
- **Category:** maintainability / security (least privilege)
- **Where:**
  - `db/safety.py:29` (`PROTECTED_DATABASE_PORTS = {5543}`), used by `db/startup.py:86` and `alembic/env.py`
  - `main.py:53` and `orchestration/runtime.py:117-118` (`PostgresSaver.setup()` on every start)

- **Why it matters:**
  - A production database that legitimately listens on 5543 makes the API refuse to start.
  - The application role must hold CREATE on the schema so it can run LangGraph's DDL at runtime.
  - The same role runs Alembic and owns every table. That means it can `TRUNCATE` or `DROP` the "append-only" audit tables: the triggers are row-level UPDATE/DELETE only (Section 4).
- **Fix:**
  - Move the port guard to test and evidence tooling.
  - Run checkpointer setup as a migration step.
  - Use separate migration-owner and runtime roles, with the runtime role limited to SELECT/INSERT/UPDATE (no TRUNCATE on audit tables).
- **Confidence:** Confirmed-by-reading.

### BE-25: Intake-flow inconsistencies

- **Severity:** P3
- **Category:** correctness
- **Where:**
  - `services/patient_intake_service.py:940-951`, together with `endpoints/patient_intake.py:63-67` (only admins can create sessions)
  - `:850-873` (abandon audit)

- **Problems:**
  - Sessions are visible only to their creator or an admin, and only admins can create them. Every `require_any_role` intake route (symptoms, answers, history, complete, abandon) therefore always returns 404 to doctors.
  - The doctor branch of these routes, and of `pre_visit_summaries._intake_context`, is dead code.
  - `abandon` records `INTAKE_SESSION_COMPLETED` with `{"outcome": "abandoned"}`, so audit queries for completions are polluted.
  - Two different sessions can each transfer into the same encounter concurrently: the `total > 0` check-then-insert at `:764` has no lock.
- **Fix:**
  - Scope sessions by patient access, or make the routes admin-only.
  - Add an `INTAKE_SESSION_ABANDONED` action.
  - Lock the encounter for the transfer.
- **Confidence:** Confirmed-by-reading.

### BE-26: Clinical-document edits and transitions are allowed after the encounter is completed or cancelled

- **Severity:** P3
- **Category:** correctness
- **Where:** `services/clinical_document_service.py:170-195, 252-307`
- **Why it matters:** Only `create_document` checks `ACTIVE_ENCOUNTER_STATUSES`. Content edits, submit, finalize and reopen still work on closed encounters, unlike intake records, which check the status for both create and update.
- **Fix:** Check the encounter status in `update_content` and `_transition` as well; for example, allow only finalize of already-pending documents.
- **Confidence:** Confirmed-by-reading.

### BE-27: Performance hot spots

- **Severity:** P3
- **Category:** performance
- **Where:**
  - **N+1 queries:** `patient_history_service.py:117-155` runs two queries per encounter, for up to 51 encounters. It is called on every pre-visit summary and every proposal generation.
  - **Unindexable matching:** `patient_repository.py:63-133` applies `regexp_replace`, `lower` and `btrim` to columns with no functional index, so every identify or registration scans the patients table sequentially.
  - **Wasted join:** `encounter_repository.py:90` adds `joinedload(Encounter.patient)` that `EncounterPublic` never serializes, loading PHI for nothing.
  - **Per-request SQLite write:** `core/traffic.py:148-166` runs `BEGIN IMMEDIATE` with `synchronous=EXTRA` and `journal_mode=DELETE`, plus a prune DELETE, on **every** API request. That serializes all workers on an fsync.
  - **Unbounded offset:** pagination `offset` has no upper bound.
  - **Unescaped LIKE:** the admin patient search does not escape LIKE wildcards.
  - **Missing FK index:** `audit_events.actor_id` has no index, although `/audit-events?actor_id=` filters on it (Section 4).
- **Fix:**
  - Batch the history queries with an IN query plus a window function.
  - Add expression indexes for the matching predicates.
  - Drop the unused join.
  - Use WAL mode or an in-memory token bucket with periodic sync.
  - Add the missing indexes.
- **Confidence:** Confirmed-by-reading. There is no runtime measurement.

### BE-28: Maintainability

- **Severity:** P3
- **Category:** maintainability
- **Where:** Section 5 metrics.
- **Problems:**
  - Two oversized classes: `PatientIntakeService` (886 lines) and `WorkflowOrchestrationService` (734 lines).
  - 14 functions exceed 80 lines, the largest application function being `_regenerate_draft` at 128 lines.
  - Function-local imports in `ClinicalProposalDecisionService._projection` (`clinical_proposal_decision_service.py:257-259`) work around import cycles between schemas and the LLM package.
  - 7 `AuditAction` members are unused.
  - The production graph wires `MockWorkflowActionService`.
  - Transaction ownership is a convention described in docstrings: services must not commit and `IdempotencyService` commits. It is not enforced. Three code paths commit on their own: `patient_files.py:169`, `workflow_orchestration_service.py:272` and `:433`.
- **Fix:**
  - Split the intake service by phase and the orchestration service into start, resume and read.
  - Move the shared schema types to break the import cycle.
  - Add a unit-of-work wrapper.
- **Confidence:** Confirmed-by-reading.

### BE-29: Schema drift and DB-level gaps

- **Severity:** P3
- **Category:** data-integrity / maintainability
- **Where:** Section 4.
- **Summary:**
  - `pre_visit_summaries.generation_status` has its CHECK only in the migration.
  - The `document_revisions` check names are double-prefixed and hashed in production but plain in the ORM, so the test schema differs from production.
  - Autogenerate would propose dropping the four LangGraph checkpoint tables.
  - 27 foreign-key columns are unindexed. No foreign key has `ondelete`.
  - The append-only triggers do not block `TRUNCATE`.
  - Stale `.pyc` files for three deleted revisions sit in `alembic/versions/__pycache__/`.
- **Fix:** See the "impact" column in Section 4.
- **Confidence:**
  - Confirmed by the sub-reviewer.
  - I spot-checked two items myself: the `pre_visit_summary` check and the `document_revisions` names.

### Verified correct (checked and found sound)

**SQL construction.**
- No f-string or concatenated SQL anywhere in scope.
- The `text()` calls (`workflow_orchestration_service.py:604`, `workflow_action_service.py:232`) use bound parameters.
- The `literal_column` usages (`patient_repository.py:84-126`) render constant templates from `identity_normalization.py:29-36`, and the compared values are bound.

**JWT.**
- The algorithm is pinned to a `Literal` HS256/384/512 and decoded with `algorithms=[configured]`.
- `sub`, `role`, `iat`, `exp` and `type` are required. NumericDates must be integers, `iat < exp` is enforced and `type == "access"` is checked.
- Decode errors are normalized without echoing claims.
- In staging and production the secret must meet a minimum length for the algorithm, contain at least 8 distinct characters, and contain no placeholder markers.
- The user is reloaded from the DB on every request, inactive users get 403, and the role comes from the DB.

**Passwords.**
- bcrypt with cost 12 (`password.py:25`).
- Passwords over 72 bytes are rejected at schema and hash time, never truncated.
- Lone surrogates are rejected without chaining the exception that holds the password.
- A dummy hash equalizes timing for unknown emails.
- Emails are lower-cased on write and lookup.

**Admin provisioning.** Admins can only be created through the local CLI (`provision_admin.py`). Public registration cannot create admins.

**Route protection.** All 83 non-public routes carry an auth dependency. No admin-only mutation is reachable by doctors: patients, encounters, appointments, intake records, billing writes, file delete, the audit log and the user list are all `require_admin`.

**Encounter-scoped access.** These resources consistently go through `get_scoped_encounter` or an equivalent SQL join, with non-disclosing 404s:
- intake records
- clinical documents
- workflows, revisions and actions
- patient tasks
- communication drafts
- records retrieval

Child-by-id lookups re-derive scope from the stored row, for example `intake_service.py:82-89` and `clinical_document_service.py:113-121`.

**Patient-scoped access.** These modules use one `PatientAccessService` with non-disclosing 404s, and authorize before any query:
- medications
- files
- billing reads
- counselling
- pre-visit summaries
- proposals

**Idempotency.**
- A DB unique constraint plus flush detects races.
- `authorize()` runs before the reservation and again before any replay.
- The fingerprint mismatch check works, and a single commit covers placeholder, mutation, audit and stored response.

**Mutation audits.** Audit rows are written in the same transaction as the mutation, with no commit in `AuditService`. Sensitive top-level keys are refused.

**Optimistic concurrency where present.** Clinical documents, intake sessions and proposal decisions use an atomic `UPDATE ... WHERE version = :expected` with a rowcount check.

**Appointment double-booking.** An exclusion constraint plus a savepoint, with classification by SQLSTATE 23P01 and the constraint name. Deadlock, serialization failure and aborted transactions map to 503 retryable.

**Payments.**
- `SELECT ... FOR UPDATE` on the invoice, and the balance is recomputed from the payment rows.
- Integer minor units throughout, with strict bounds and a total cap.
- Totals are computed on the server, and CHECK constraints tie the totals together.

**Workflow actions.**
- Logical-action hash, advisory lock, unique constraint and a savepoint claim.
- A side effect cannot run twice, and retry from failed is allowed only when no side-effect row is linked.
- The gate re-derives the patient, encounter and doctor from the DB, never from the request body.

**File storage.**
- Server-generated UUID names, and extensions limited to `[a-z0-9]{1,10}`.
- The resolved path must sit exactly two levels under the root.
- Writes go to a temp file, then fsync and `os.replace`.
- Size is enforced while streaming, and the content type is checked against an allow-list (declared type only; the code documents this).
- Downloads are sent with `nosniff`, `attachment` and an RFC 5987 filename.

**Logging.** The formatter emits only allow-listed scalar fields and drops message text and exceptions, so PHI and secrets cannot reach logs through log messages. The 422 details redact credential-like inputs.

**Pagination.** Every list endpoint uses `limit` between 1 and 100. Invoice lines are capped at 200 by the schema.

**Request bodies on clinical paths.** Clinical POST/PUT/PATCH bodies are byte-capped before routing, including chunked bodies.

**Async safety.** There are no `async def` endpoints. Traffic-control SQLite work is offloaded to the threadpool, so nothing blocks the event loop on the request path.

**Container.**
- Digest-pinned base image and a non-root user.
- Settings are validated in the entrypoint.
- Migrations are never run on start, and startup refuses a DB that is not at the Alembic head.

**Migrations.** The chain is linear with a single head. Every migration has a downgrade. The ORM and migrations match on columns, types, foreign keys, indexes, uniques and enums (Section 4).

---

## 4. Models vs migrations drift

**Basis.**
- **Revision chain:** linear and complete, 19 revisions with a single head. It runs from `d892ee483d67`, which creates `users`, to `5a1f8c3b7d29`, which creates `counselling_sessions`.
- **Tables:** 22 tables exist on both sides, and none is missing from either side.
- **Matching attributes:** column names, types, lengths, nullability, foreign-key targets and names, index and unique names, and enum value sets all match.
- **Shared naming convention:** `env.py` passes `target_metadata`, so migration ops get the `db/base.py` naming convention too.

| # | table | item | ORM | migration | difference | impact |
|---|---|---|---|---|---|---|
| 1 | document_revisions | check-constraint names | `document_revision.py:97-98` `name="version_number_positive"` | `e4f7a91c2b08:96-99` `name="ck_document_revisions_version_number_positive"` (not wrapped in `op.f()`) | The convention prefixes the name again. Production names are over 63 characters and get truncated and hashed (`ck_document_revisions_ck_document_revisions_version_num_40a5`). The test schema (`create_all`) uses the short names. | P3: a future drop or rename by name passes in tests and fails in production. |
| 2 | pre_visit_summaries | `generation_status` CHECK | `pre_visit_summary.py:66` plain `String(32)`, no check | `d9e1f4b6c31c:73-76` `CHECK (generation_status IN ('generated','degraded','failed'))` | Exists in production only; tests do not enforce it. | P2/P3: test and production behaviour diverge. |
| 3 | workflow_action_executions | `input_metadata`, `result_metadata` defaults | `workflow_action_execution.py:64-65` no default | `f3b7c1a84e20:62-73` `server_default '{}'::jsonb` | Server default exists in production only (masked because `compare_server_default` is off). | P3 |
| 4 | clinical_proposals | `rationale` default | `clinical_proposal.py:70` `default=""` (Python side) | `e1a2b3c4d51c:70` `server_default=""` | Server default exists in production only. | P3 |
| 5 | proposal_decisions | three CHECK names over 63 characters | `proposal_decision.py:72-88` | `e1a2b3c4d51c:136-148`, `f2a3b4c5d62c:22,27` | Both sides agree, but the DB names are truncated with a hash (`..._b394`, `..._0944`, `..._7f38`), so the metadata name differs from the DB name. | P3: matching errors by constraint name would silently miss. |
| 6 | invoices, invoice_lines, payments, medication_records, counselling_sessions | check names in docstrings | e.g. `invoice.py:17-18` cites `ck_invoices_amount_paid_within_total` | `7c2d9e4a1b68:100-102` | The real name is `ck_invoices_invoices_amount_paid_within_total` (double table prefix). The code is consistent; the docstrings are wrong. | P3 |
| 7 | checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations | created by `PostgresSaver.setup()` at runtime | not in the ORM | not in the migrations; `env.py` has no `include_object` | `alembic revision --autogenerate` against a live DB would propose `drop_table` for all four. | P2: a careless autogenerate destroys workflow state. |
| 8 | all tables | `ondelete` | none | none | Every foreign key is NO ACTION. Deleting a parent fails, or scans an unindexed child table. | P3 |
| 9 | audit_events, document_revisions, pre_visit_summaries, proposal_decisions | append-only triggers | the ORM mirrors the DDL via `after_create` (`audit_event.py:94` and others) | `27a2751926f7:32-43,79`, `e4f7a91c2b08:25-66`, `d9e1f4b6c31c:22-34`, `e1a2b3c4d51c:32-44` | Row-level `BEFORE UPDATE OR DELETE` only. **TRUNCATE is not blocked**, and the owning role can also DROP the tables or disable the triggers. | P2/P3: weaker tamper resistance than the "append-only" claim. |
| 10 | (none) | stale compiled revisions | – | `alembic/versions/__pycache__/` holds `.pyc` files for `0633bed84201`, `c87511d13887` and `6eacadcba118` (the last revises `d892ee483d67`) | Inert today, because there is no `sourceless` setting. A DB stamped with one of these ids would fail with "Can't locate revision". | P3 |
| 11 | env.py | URL handling | – | `env.py:30` `config.set_main_option("sqlalchemy.url", ...)` | ConfigParser interpolation means a URL containing `%`, such as a percent-encoded password, raises an error. | P3 |

**Foreign-key columns without an index (27).**
- `patients.created_by_id`
- `encounters.created_by_id`
- `intake_records.recorded_by_id`
- `clinical_documents.authored_by_id`, `reviewed_by_id`
- **`appointments.encounter_id`**: queried by `list_for_encounter`.
- `appointments.created_by_id`
- **`audit_events.actor_id`**: filtered by `/audit-events?actor_id=` on the fastest-growing table.
- `document_revisions.source_revision_id`, `reviewer_id`
- `workflow_action_executions.created_by_id`
- `patient_tasks.created_by_id`
- `communication_drafts.created_by_id`
- `patient_intake_sessions.created_by_id`
- `pre_visit_summaries.created_by_id`
- `clinical_proposals.created_by_id`
- `medication_records.encounter_id`, `prescribed_by_id`, `created_by_id`
- `patient_files.encounter_id`, `uploaded_by_id`
- `invoices.encounter_id`, `created_by_id`
- `payments.recorded_by_id`
- `counselling_sessions.encounter_id`, `counsellor_id`, `recorded_by_id`

**Redundant indexes (P3).** `ix_medication_records_patient_id`, `ix_invoices_patient_id` and `ix_counselling_sessions_patient_id` are each covered by a composite index that starts with `patient_id`.

**Verified consistent.**
- The `patient_intake_sessions.status` declarations differ: the ORM uses `Enum(native_enum=False)` and the migration uses `String(30)` plus a CHECK. Both produce the same DB object.
- The appointment exclusion constraint and the `btree_gist` extension match.
- Every server default declared in the ORM exists in the migrations.
- `invoices.sequence_number` is an Identity column on both sides.
- Every enum value set matches its migration CHECK or enum.

---

## 5. Quality metrics

**Method.**
- **AST script:** I ran a read-only Python `ast` script from the session scratchpad, not the repository. Files covered:
  - `app/main.py`
  - `app/{api,services,repositories,models,schemas,db,core,security,dependencies,workflow_actions}/**/*.py`, with the six excluded AI service modules removed
  - `alembic/**/*.py`
- **TODO and pass searches:** regex for TODO, FIXME, XXX and HACK, and a grep for bare `pass` lines.

**Size.**

| metric | value |
|---|---|
| files analysed | 186 |
| physical LOC | 23,534 |
| functions and methods | 843 |
| functions over 80 lines | **14** |
| classes over 500 lines | **2** |

**Largest functions.** Application code only; the migration `upgrade()` bodies of 280, 156, 110, 104 and 79 lines are excluded.

| function | location | lines |
|---|---|---|
| `_regenerate_draft` | `workflow_orchestration_service.py:437` | 128 |
| `transfer_to_encounter` | `patient_intake_service.py:711` | 120 |
| `get_history` | `patient_history_service.py:76` | 112 |
| `resume_workflow` | `workflow_orchestration_service.py:310` | 105 |
| `start_session` | `patient_intake_service.py:233` | 99 |
| `decide` | `clinical_proposal_decision_service.py:60` | 95 |
| `generate_proposals` | `clinical_proposal_service.py:118` | 94 |
| `start_workflow` | `workflow_orchestration_service.py:158` | 88 |
| `execute` | `workflow_action_service.py:128` | 87 |
| `_assemble_result` | `records_retrieval_service.py:250` | 84 |
| `observed` | `core/observability.py:207` | 79 |
| `register_exception_handlers` | `core/exceptions.py:853` | 78 |

**Largest classes.**

| class | lines |
|---|---|
| `PatientIntakeService` | 886 |
| `WorkflowOrchestrationService` | 734 |
| `WorkflowActionService` | 289 |
| `ClinicalDocumentService` | 249 |

**Broad `except Exception`.** There are 9 handlers, and **all of them re-raise or translate**; none swallows the error:
- `patient_file_service.py:114`
- `workflow_orchestration_service.py:217, 382, 516, 581, 613`
- `core/middleware.py:50`
- `core/observability.py:261`
- `workflow_actions/approval.py:107`

The orchestration ones translate any graph failure into a generic `WorkflowExecutionError`, which hides the root cause (BE-20).

**Other counts.**
- TODO, FIXME, XXX and HACK markers: **0**.
- `raise NotImplementedError`: **0**.
- Bare `pass` bodies: **0**.
- Function-local imports: 7.
  - 3 are a circular-import workaround in `clinical_proposal_decision_service.py:257-259`.
  - 4 are in `core/exceptions.py:856-861`, where FastAPI imports are deferred.
- Public functions without a docstring: 329 of 508. Most are Pydantic validators, migration `upgrade`/`downgrade`, simple repository methods and route handlers. Module docstrings are present and detailed almost everywhere.
- Functions without a return annotation: 42. Most are the idempotent route handlers, which return `JSONResponse` without annotating it.
- Unused `AuditAction` members: 7 of 67, found by a cross-reference grep (listed in BE-02).

**Hard-coded or mock responses in production paths.**
- `MockWorkflowActionService` in the compiled graph (`orchestration/graph.py:86`).
- Phase-1 `/doctor/ping` and `/admin/ping`.
- No other canned responses found.

---

## 6. Limits of this review

- I did not inspect the AI modules listed in the scope note beyond their call sites. I also did not inspect `app/llm` (except the lease handling in `llm/client.py:130-175`), `app/rag`, `app/mcp`, `app/orchestration` (except `runtime.py`, `graph.py` and the mocks, where relevant) or `app/evaluation`.
- I skimmed the large schema files rather than reading them line by line: `patient_intake.py` (398), `clinical_proposal.py` (411), `pre_visit_summary.py` (258), `workflow.py` (158), `workflow_action.py` (140) and `knowledge.py` (147). I also skimmed `proposal_validation.py`.
- Nothing was executed. Race conditions (BE-06, BE-16, BE-25) and the framework DoS (BE-08) are derived from reading the code and the framework source, not reproduced.
- The detailed models-vs-migrations comparison was done by a delegated sub-reviewer; I spot-checked two of its rows.
