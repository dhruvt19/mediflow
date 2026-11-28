# Database design and data management

## Stores and ownership

The 22 tables below are extracted from imported SQLAlchemy metadata without opening a database connection. They describe application declarations, not a measured deployed schema. Alembic migrations are the authority for database-only triggers, exclusion constraints and actual evolution. LangGraph checkpoint tables are managed by the checkpoint library/runtime and are separate from these 22 business entities; absence from the ORM list does not mean checkpoint persistence is absent.

PostgreSQL stores users, clinical/operational records, audit entries, idempotency state and explicit action outcomes. Qdrant and Elasticsearch hold a controlled knowledge corpus and chunk metadata, not general patient records. A local filesystem store holds patient attachment bytes and the relational table holds their metadata. SQLite stores single-host traffic-control state. Evaluation artifacts are filesystem JSON/Markdown/text and case-level durable files; they are not extra patient tables.

UUIDs identify principal records; foreign keys connect patient, encounter, user and downstream entities. JSONB holds progressive interview state and structured content. CHECK/unique/index declarations backstop field/state invariants. Authorization is enforced in application services and scoped queries; no verified PostgreSQL row-level-security policy or encrypted-at-rest deployment is asserted.

## Relationships and invariants

A patient has encounters, appointments and patient-level history extensions. Encounters belong to patients and reference an assigned doctor; intake records and clinical documents refer to encounters. Revisions refer to a clinical document and workflow identity. Proposal decisions refer to proposals. Invoice lines and payments refer to an invoice, with optional encounter anchoring at invoice level. Actor foreign keys preserve attribution. Some workflow IDs are logical identities instead of foreign keys to an ORM workflow row; graph state is checkpoint-managed.

Clinical documents carry an optimistic version. Progressive intake state similarly uses expected-version updates; stale writes yield a conflict. Appointments combine application checks with a migration-defined GiST exclusion constraint for active overlapping slots. Audit events have append-only database protections in migration code. Billing locks the invoice row, computes server-side totals in integer minor units, appends payment rows and prevents overpayment with service and database checks. PostgreSQL sequence values can have gaps after rollback; an identity sequence should not be described as universally gapless even where a model comment uses that wording.

Services generally leave commits to their caller so row changes and audit events can be atomic. Graph checkpoint commits are a separate boundary. Blob writes and relational commits are also separate resources; compensation/reconciliation must be assessed for failures. `LocalFileStorage` uses bounded streaming, hashing, temporary writes, fsync and atomic rename, which protects complete-object visibility but is not a distributed DB/filesystem transaction.

## Lifecycle, migration and recovery

Alembic revisions version schema creation and constraints. Startup verifies database identity/head rather than silently migrating an arbitrary target. Test fixtures and legacy ordinary pytest paths can create/drop schema; the report used the explicit database-free runner. No migration was executed and no database contents were inspected.

Backup/recovery scripts and plans exist (`scripts/backup_recovery.py` where present and `docs/mf45-*`). These are not proof of current production recovery-point/recovery-time objectives, tested cloud retention, or a valid current backup. Account deletion, medical-record retention/legal holds, cross-store erasure, managed encryption/KMS and multi-region failover are not established by this report. Private records, actual file objects and `.env` values were not read.

## Complete relational dictionary

Every row below is source-extracted. Nullable/type/index declarations are included as evidence; cross-table meaning follows actual foreign keys. ORM metadata does not enumerate all migration-only constraints.


### Table: appointments

Source: `backend/app/models/appointment.py:42` (Appointment).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| doctor_id | UUID | False | index | users.id |
| encounter_id | UUID | True | - | encounters.id |
| scheduled_start | TIMESTAMP WITH TIME ZONE | False | - | - |
| scheduled_end | TIMESTAMP WITH TIME ZONE | False | - | - |
| status | VARCHAR(20) | False | - | - |
| reason | VARCHAR(1000) | False | - | - |
| created_by_id | UUID | False | - | users.id |
| action_execution_id | UUID | True | unique | workflow_action_executions.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_appointments_doctor_id_users; ExcludeConstraint ex_appointments_doctor_time_overlap; ForeignKeyConstraint fk_appointments_action_execution_id; ForeignKeyConstraint fk_appointments_patient_id_patients; PrimaryKeyConstraint pk_appointments; ForeignKeyConstraint fk_appointments_encounter_id_encounters; UniqueConstraint uq_appointments_action_execution_id; CheckConstraint ck_appointments_appointment_status [appointments.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_appointments_created_by_id_users.
Indexes: ix_appointments_patient_id (patient_id); ix_appointments_doctor_id (doctor_id).

### Table: audit_events

Source: `backend/app/models/audit_event.py:69` (AuditEvent).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| actor_id | UUID | True | - | users.id |
| action | VARCHAR(100) | False | index | - |
| entity_type | VARCHAR(50) | False | index | - |
| entity_id | UUID | False | index | - |
| outcome | VARCHAR(20) | False | - | - |
| event_metadata | JSONB | False | - | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | index | - |

Constraints: PrimaryKeyConstraint pk_audit_events; CheckConstraint ck_audit_events_audit_outcome [audit_events.outcome IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_audit_events_actor_id_users.
Indexes: ix_audit_events_action (action); ix_audit_events_entity_id (entity_id); ix_audit_events_created_at (created_at); ix_audit_events_entity_type (entity_type).

### Table: clinical_documents

Source: `backend/app/models/clinical_document.py:41` (ClinicalDocument).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| encounter_id | UUID | False | index | encounters.id |
| document_type | VARCHAR(30) | False | - | - |
| status | VARCHAR(20) | False | - | - |
| content | VARCHAR | False | - | - |
| version | INTEGER | False | - | - |
| rejection_reason | VARCHAR(2000) | True | - | - |
| authored_by_id | UUID | False | - | users.id |
| reviewed_by_id | UUID | True | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_clinical_documents_authored_by_id_users; CheckConstraint ck_clinical_documents_clinical_document_status [clinical_documents.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_clinical_documents_encounter_id_encounters; PrimaryKeyConstraint pk_clinical_documents; CheckConstraint ck_clinical_documents_clinical_document_type [clinical_documents.document_type IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_clinical_documents_reviewed_by_id_users.
Indexes: ix_clinical_documents_encounter_id (encounter_id).

### Table: clinical_proposals

Source: `backend/app/models/clinical_proposal.py:32` (ClinicalProposal).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | index | encounters.id |
| kind | VARCHAR(64) | False | - | - |
| action | VARCHAR(1000) | False | - | - |
| rationale | VARCHAR(2000) | False | - | - |
| grounding_verdict | VARCHAR(32) | False | - | - |
| grounding_reason | VARCHAR(32) | False | - | - |
| evidence | JSONB | False | - | - |
| evidence_refs | JSONB | False | - | - |
| conflicts | JSONB | False | - | - |
| information_gaps | JSONB | False | - | - |
| proposer | JSONB | False | - | - |
| status | VARCHAR(32) | False | - | - |
| version | INTEGER | False | - | - |
| correlation_id | VARCHAR(64) | True | index | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_clinical_proposals_patient_id_patients; CheckConstraint ck_clinical_proposals_clinical_proposal_kind [kind IN ('review_medication_list','confirm_missing_information','reconcile_conflicting_records','confirm_during_visit','other_workflow_review')]; ForeignKeyConstraint fk_clinical_proposals_encounter_id_encounters; PrimaryKeyConstraint pk_clinical_proposals; CheckConstraint ck_clinical_proposals_clinical_proposal_grounding_verdict [grounding_verdict IN ('supported','contradicted','unverifiable','unsupported')]; CheckConstraint ck_clinical_proposals_clinical_proposal_version_positive [version >= 1]; CheckConstraint ck_clinical_proposals_clinical_proposal_status [status IN ('proposed','accepted','modified','rejected')]; ForeignKeyConstraint fk_clinical_proposals_created_by_id_users.
Indexes: ix_clinical_proposals_correlation_id (correlation_id); ix_clinical_proposals_patient_id (patient_id); ix_clinical_proposals_encounter_id (encounter_id).

### Table: communication_drafts

Source: `backend/app/models/communication_draft.py:37` (CommunicationDraft).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | False | index | encounters.id |
| workflow_id | UUID | False | index | - |
| action_execution_id | UUID | False | unique | workflow_action_executions.id |
| communication_type | VARCHAR(40) | False | - | - |
| subject | VARCHAR(200) | False | - | - |
| body | VARCHAR(8000) | False | - | - |
| status | VARCHAR(20) | False | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: CheckConstraint ck_communication_drafts_communication_draft_type [communication_drafts.communication_type IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_communication_drafts_created_by_id_users; CheckConstraint ck_communication_drafts_communication_draft_status [communication_drafts.status IN (__[POSTCOMPILE_param_1])]; UniqueConstraint uq_communication_drafts_action_execution_id; ForeignKeyConstraint fk_communication_drafts_action_execution_id; ForeignKeyConstraint fk_communication_drafts_patient_id_patients; PrimaryKeyConstraint pk_communication_drafts; ForeignKeyConstraint fk_communication_drafts_encounter_id_encounters.
Indexes: ix_communication_drafts_encounter_id (encounter_id); ix_communication_drafts_patient_id (patient_id); ix_communication_drafts_workflow_id (workflow_id).

### Table: counselling_sessions

Source: `backend/app/models/counselling_session.py:70` (CounsellingSession).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | - | encounters.id |
| topic | VARCHAR(255) | False | - | - |
| category | VARCHAR(30) | False | - | - |
| format | VARCHAR(20) | False | - | - |
| session_date | TIMESTAMP WITH TIME ZONE | False | - | - |
| duration_minutes | INTEGER | True | - | - |
| counsellor_id | UUID | False | - | users.id |
| summary | VARCHAR(4000) | False | - | - |
| understanding | VARCHAR(30) | False | - | - |
| materials_provided | VARCHAR(1000) | True | - | - |
| follow_up_required | BOOLEAN | False | - | - |
| follow_up_notes | VARCHAR(2000) | True | - | - |
| recorded_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_counselling_sessions; CheckConstraint ck_counselling_sessions_counselling_category [counselling_sessions.category IN (__[POSTCOMPILE_param_1])]; CheckConstraint ck_counselling_sessions_counselling_format [counselling_sessions.format IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_counselling_sessions_counsellor_id_users; CheckConstraint ck_counselling_sessions_counselling_sessions_duration_positive [duration_minutes > 0]; CheckConstraint ck_counselling_sessions_counselling_outcome [counselling_sessions.understanding IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_counselling_sessions_recorded_by_id_users; ForeignKeyConstraint fk_counselling_sessions_encounter_id_encounters; ForeignKeyConstraint fk_counselling_sessions_patient_id_patients.
Indexes: ix_counselling_sessions_patient_id_session_date (patient_id, session_date); ix_counselling_sessions_patient_id (patient_id).

### Table: document_revisions

Source: `backend/app/models/document_revision.py:82` (DocumentRevision).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| workflow_id | UUID | False | - | - |
| encounter_id | UUID | False | - | encounters.id |
| clinical_document_id | UUID | True | unique | clinical_documents.id |
| version_number | INTEGER | False | - | - |
| generation_attempt | INTEGER | False | - | - |
| content | VARCHAR | False | - | - |
| structured_payload | JSONB | False | - | - |
| prompt_version | VARCHAR(100) | True | - | - |
| llm_model | VARCHAR(200) | True | - | - |
| source_revision_id | UUID | True | - | document_revisions.id |
| reviewer_feedback | VARCHAR(2000) | True | - | - |
| reviewer_id | UUID | True | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_document_revisions_clinical_document_id_clinical_documents; CheckConstraint ck_document_revisions_generation_attempt_nonnegative [generation_attempt >= 0]; ForeignKeyConstraint fk_document_revisions_encounter_id_encounters; PrimaryKeyConstraint pk_document_revisions; UniqueConstraint uq_document_revisions_clinical_document_id; ForeignKeyConstraint fk_document_revisions_reviewer_id_users; ForeignKeyConstraint fk_document_revisions_source_revision_id_document_revisions; UniqueConstraint uq_document_revisions_workflow_id_version_number; UniqueConstraint uq_document_revisions_workflow_id_generation_attempt; CheckConstraint ck_document_revisions_version_number_positive [version_number >= 1].
Indexes: ix_document_revisions_workflow_id (workflow_id); ix_document_revisions_encounter_id (encounter_id).

### Table: encounters

Source: `backend/app/models/encounter.py:31` (Encounter).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| assigned_doctor_id | UUID | False | index | users.id |
| created_by_id | UUID | False | - | users.id |
| status | VARCHAR(20) | False | - | - |
| reason | VARCHAR(1000) | False | - | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: CheckConstraint ck_encounters_encounter_status [encounters.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_encounters_created_by_id_users; ForeignKeyConstraint fk_encounters_patient_id_patients; PrimaryKeyConstraint pk_encounters; ForeignKeyConstraint fk_encounters_assigned_doctor_id_users.
Indexes: ix_encounters_assigned_doctor_id (assigned_doctor_id); ix_encounters_patient_id (patient_id).

### Table: idempotency_keys

Source: `backend/app/models/idempotency_key.py:23` (IdempotencyKey).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| idempotency_key | VARCHAR(255) | False | - | - |
| endpoint | VARCHAR(255) | False | - | - |
| request_fingerprint | VARCHAR(64) | False | - | - |
| response_status_code | INTEGER | True | - | - |
| response_body | JSONB | True | - | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_idempotency_keys; UniqueConstraint uq_idempotency_keys_key_endpoint.

### Table: intake_records

Source: `backend/app/models/intake_record.py:31` (IntakeRecord).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| encounter_id | UUID | False | index | encounters.id |
| structured_fields | JSONB | False | - | - |
| validation_status | VARCHAR(20) | False | - | - |
| recorded_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_intake_records_recorded_by_id_users; ForeignKeyConstraint fk_intake_records_encounter_id_encounters; CheckConstraint ck_intake_records_intake_validation_status [intake_records.validation_status IN (__[POSTCOMPILE_param_1])]; PrimaryKeyConstraint pk_intake_records.
Indexes: ix_intake_records_encounter_id (encounter_id).

### Table: invoice_lines

Source: `backend/app/models/invoice.py:153` (InvoiceLine).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| invoice_id | UUID | False | index | invoices.id |
| description | VARCHAR(500) | False | - | - |
| quantity | INTEGER | False | - | - |
| unit_price_minor | BIGINT | False | - | - |
| line_total_minor | BIGINT | False | - | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: CheckConstraint ck_invoice_lines_invoice_lines_unit_price_nonnegative [unit_price_minor >= 0]; PrimaryKeyConstraint pk_invoice_lines; CheckConstraint ck_invoice_lines_invoice_lines_line_total_nonnegative [line_total_minor >= 0]; ForeignKeyConstraint fk_invoice_lines_invoice_id_invoices; CheckConstraint ck_invoice_lines_invoice_lines_quantity_positive [quantity >= 1]; CheckConstraint ck_invoice_lines_invoice_lines_total_matches_quantity_price [line_total_minor = quantity * unit_price_minor].
Indexes: ix_invoice_lines_invoice_id (invoice_id).

### Table: invoices

Source: `backend/app/models/invoice.py:59` (Invoice).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | - | encounters.id |
| sequence_number | INTEGER | False | unique | - |
| status | VARCHAR(20) | False | - | - |
| issue_date | DATE | True | - | - |
| due_date | DATE | True | - | - |
| currency | VARCHAR(3) | False | - | - |
| subtotal_minor | BIGINT | False | - | - |
| tax_minor | BIGINT | False | - | - |
| total_minor | BIGINT | False | - | - |
| amount_paid_minor | BIGINT | False | - | - |
| notes | VARCHAR(2000) | True | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_invoices_encounter_id_encounters; CheckConstraint ck_invoices_invoices_total_matches_parts [total_minor = subtotal_minor + tax_minor]; CheckConstraint ck_invoices_invoice_status [invoices.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_invoices_patient_id_patients; CheckConstraint ck_invoices_invoices_amount_paid_nonnegative [amount_paid_minor >= 0]; PrimaryKeyConstraint pk_invoices; ForeignKeyConstraint fk_invoices_created_by_id_users; CheckConstraint ck_invoices_invoices_tax_nonnegative [tax_minor >= 0]; CheckConstraint ck_invoices_invoices_amount_paid_within_total [amount_paid_minor <= total_minor]; UniqueConstraint uq_invoices_sequence_number; CheckConstraint ck_invoices_invoices_total_nonnegative [total_minor >= 0]; CheckConstraint ck_invoices_invoices_subtotal_nonnegative [subtotal_minor >= 0].
Indexes: ix_invoices_patient_id_status (patient_id, status); ix_invoices_patient_id (patient_id).

### Table: medication_records

Source: `backend/app/models/medication_record.py:42` (MedicationRecord).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | - | encounters.id |
| name | VARCHAR(255) | False | - | - |
| strength | VARCHAR(100) | True | - | - |
| dose | VARCHAR(255) | True | - | - |
| route | VARCHAR(50) | True | - | - |
| frequency | VARCHAR(100) | True | - | - |
| indication | VARCHAR(500) | True | - | - |
| status | VARCHAR(20) | False | - | - |
| start_date | DATE | True | - | - |
| end_date | DATE | True | - | - |
| prescribed_by_id | UUID | True | - | users.id |
| notes | VARCHAR(2000) | True | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_medication_records; ForeignKeyConstraint fk_medication_records_encounter_id_encounters; ForeignKeyConstraint fk_medication_records_patient_id_patients; CheckConstraint ck_medication_records_medication_records_date_range [end_date IS NULL OR start_date IS NULL OR end_date >= start_date]; CheckConstraint ck_medication_records_medication_status [medication_records.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_medication_records_prescribed_by_id_users; ForeignKeyConstraint fk_medication_records_created_by_id_users.
Indexes: ix_medication_records_patient_id (patient_id); ix_medication_records_patient_id_status (patient_id, status).

### Table: patient_files

Source: `backend/app/models/patient_file.py:45` (PatientFile).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | - | encounters.id |
| category | VARCHAR(20) | False | - | - |
| original_filename | VARCHAR(255) | False | - | - |
| stored_filename | VARCHAR(255) | False | unique | - |
| content_type | VARCHAR(100) | False | - | - |
| size_bytes | BIGINT | False | - | - |
| sha256 | VARCHAR(64) | False | index | - |
| description | VARCHAR(1000) | True | - | - |
| uploaded_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_patient_files_encounter_id_encounters; ForeignKeyConstraint fk_patient_files_patient_id_patients; UniqueConstraint uq_patient_files_stored_filename; PrimaryKeyConstraint pk_patient_files; CheckConstraint ck_patient_files_patient_file_category [patient_files.category IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_patient_files_uploaded_by_id_users.
Indexes: ix_patient_files_patient_id (patient_id); ix_patient_files_sha256 (sha256).

### Table: patient_intake_sessions

Source: `backend/app/models/patient_intake_session.py:32` (PatientIntakeSession).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | True | index | patients.id |
| encounter_id | UUID | True | index | encounters.id |
| status | VARCHAR(30) | False | - | - |
| version | INTEGER | False | - | - |
| state | JSONB | False | - | - |
| created_by_id | UUID | False | - | users.id |
| correlation_id | VARCHAR(64) | True | index | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_patient_intake_sessions_patient_id_patients; CheckConstraint ck_patient_intake_sessions_patient_intake_session_status [patient_intake_sessions.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_patient_intake_sessions_encounter_id_encounters; ForeignKeyConstraint fk_patient_intake_sessions_created_by_id_users; PrimaryKeyConstraint pk_patient_intake_sessions.
Indexes: ix_patient_intake_sessions_correlation_id (correlation_id); ix_patient_intake_sessions_patient_id (patient_id); ix_patient_intake_sessions_encounter_id (encounter_id).

### Table: patient_tasks

Source: `backend/app/models/patient_task.py:29` (PatientTask).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | False | index | encounters.id |
| workflow_id | UUID | False | index | - |
| action_execution_id | UUID | False | unique | workflow_action_executions.id |
| title | VARCHAR(200) | False | - | - |
| description | VARCHAR(4000) | False | - | - |
| status | VARCHAR(20) | False | - | - |
| due_at | TIMESTAMP WITH TIME ZONE | True | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: CheckConstraint ck_patient_tasks_patient_task_status [patient_tasks.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_patient_tasks_created_by_id_users; ForeignKeyConstraint fk_patient_tasks_patient_id_patients; PrimaryKeyConstraint pk_patient_tasks; ForeignKeyConstraint fk_patient_tasks_encounter_id_encounters; UniqueConstraint uq_patient_tasks_action_execution_id; ForeignKeyConstraint fk_patient_tasks_action_execution_id.
Indexes: ix_patient_tasks_encounter_id (encounter_id); ix_patient_tasks_workflow_id (workflow_id); ix_patient_tasks_patient_id (patient_id).

### Table: patients

Source: `backend/app/models/patient.py:19` (Patient).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| first_name | VARCHAR(255) | False | - | - |
| last_name | VARCHAR(255) | False | index | - |
| date_of_birth | DATE | False | - | - |
| sex | VARCHAR(20) | False | - | - |
| phone_number | VARCHAR(30) | False | - | - |
| email | VARCHAR(255) | True | - | - |
| address | VARCHAR(500) | True | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_patients; ForeignKeyConstraint fk_patients_created_by_id_users.
Indexes: ix_patients_last_name (last_name).

### Table: payments

Source: `backend/app/models/payment.py:40` (Payment).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| invoice_id | UUID | False | index | invoices.id |
| amount_minor | BIGINT | False | - | - |
| method | VARCHAR(20) | False | - | - |
| reference | VARCHAR(100) | True | - | - |
| paid_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| recorded_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: CheckConstraint ck_payments_payments_amount_positive [amount_minor > 0]; CheckConstraint ck_payments_payment_method [payments.method IN (__[POSTCOMPILE_param_1])]; PrimaryKeyConstraint pk_payments; ForeignKeyConstraint fk_payments_recorded_by_id_users; ForeignKeyConstraint fk_payments_invoice_id_invoices.
Indexes: ix_payments_invoice_id (invoice_id).

### Table: pre_visit_summaries

Source: `backend/app/models/pre_visit_summary.py:52` (PreVisitSummary).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| patient_id | UUID | False | index | patients.id |
| encounter_id | UUID | True | index | encounters.id |
| version | INTEGER | False | - | - |
| generation_status | VARCHAR(32) | False | - | - |
| payload | JSONB | False | - | - |
| prompt_version | VARCHAR(64) | True | - | - |
| assertion_lexicon_version | VARCHAR(32) | True | - | - |
| correlation_id | VARCHAR(64) | True | index | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_pre_visit_summaries; ForeignKeyConstraint fk_pre_visit_summaries_created_by_id_users; ForeignKeyConstraint fk_pre_visit_summaries_encounter_id_encounters; ForeignKeyConstraint fk_pre_visit_summaries_patient_id_patients.
Indexes: ix_pre_visit_summaries_correlation_id (correlation_id); ix_pre_visit_summaries_encounter_id (encounter_id); ix_pre_visit_summaries_patient_id (patient_id).

### Table: proposal_decisions

Source: `backend/app/models/proposal_decision.py:63` (ProposalDecision).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| proposal_id | UUID | False | index | clinical_proposals.id |
| proposal_version | INTEGER | False | - | - |
| decision | VARCHAR(32) | False | - | - |
| decision_reason | VARCHAR(2000) | True | - | - |
| modification | VARCHAR(1000) | True | - | - |
| proposal_snapshot | JSONB | False | - | - |
| decided_by | UUID | False | index | users.id |
| decided_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| correlation_id | VARCHAR(64) | True | index | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: ForeignKeyConstraint fk_proposal_decisions_proposal_id_clinical_proposals; CheckConstraint ck_proposal_decisions_proposal_decision_version_positive [proposal_version >= 1]; ForeignKeyConstraint fk_proposal_decisions_decided_by_users; CheckConstraint ck_proposal_decisions_proposal_decision_rejection_reason_required [decision <> 'rejected' OR (decision_reason IS NOT NULL AND btrim(decision_reason) <> '')]; PrimaryKeyConstraint pk_proposal_decisions; CheckConstraint ck_proposal_decisions_proposal_decision_modification_matches_decision [(decision = 'modified') = (modification IS NOT NULL)]; CheckConstraint ck_proposal_decisions_proposal_decision_value [decision IN ('accepted','modified','rejected')]; CheckConstraint ck_proposal_decisions_proposal_decision_reason_only_for_rejection [decision <> 'accepted' OR (decision_reason IS NULL OR btrim(decision_reason) = '')].
Indexes: ix_proposal_decisions_proposal_id (proposal_id); ix_proposal_decisions_decided_by (decided_by); ix_proposal_decisions_correlation_id (correlation_id).

### Table: users

Source: `backend/app/models/user.py:36` (User).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| email | VARCHAR(255) | False | unique, index | - |
| password_hash | VARCHAR(255) | False | - | - |
| full_name | VARCHAR(255) | False | - | - |
| role | VARCHAR(20) | False | - | - |
| is_active | BOOLEAN | False | - | - |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |

Constraints: PrimaryKeyConstraint pk_users; CheckConstraint ck_users_user_role [users.role IN (__[POSTCOMPILE_param_1])].
Indexes: ix_users_email (email) UNIQUE.

### Table: workflow_action_executions

Source: `backend/app/models/workflow_action_execution.py:40` (WorkflowActionExecution).

| Column | SQL type | Nullable | Key / index | Reference |
| --- | --- | --- | --- | --- |
| id | UUID | False | PK | - |
| workflow_id | UUID | False | index | - |
| encounter_id | UUID | False | index | encounters.id |
| patient_id | UUID | False | index | patients.id |
| action_type | VARCHAR(64) | False | - | - |
| status | VARCHAR(20) | False | - | - |
| idempotency_key | VARCHAR(64) | False | - | - |
| input_metadata | JSONB | False | - | - |
| result_metadata | JSONB | False | - | - |
| error_code | VARCHAR(64) | True | - | - |
| error_message | VARCHAR(500) | True | - | - |
| created_by_id | UUID | False | - | users.id |
| created_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| updated_at | TIMESTAMP WITH TIME ZONE | False | - | - |
| started_at | TIMESTAMP WITH TIME ZONE | True | - | - |
| completed_at | TIMESTAMP WITH TIME ZONE | True | - | - |

Constraints: CheckConstraint ck_workflow_action_executions_workflow_action_type [workflow_action_executions.action_type IN (__[POSTCOMPILE_param_1])]; CheckConstraint ck_workflow_action_executions_workflow_action_status [workflow_action_executions.status IN (__[POSTCOMPILE_param_1])]; ForeignKeyConstraint fk_workflow_action_executions_encounter_id_encounters; ForeignKeyConstraint fk_workflow_action_executions_created_by_id_users; UniqueConstraint uq_workflow_action_executions_logical_action; ForeignKeyConstraint fk_workflow_action_executions_patient_id_patients; PrimaryKeyConstraint pk_workflow_action_executions.
Indexes: ix_workflow_action_executions_patient_id (patient_id); ix_workflow_action_executions_workflow_id (workflow_id); ix_workflow_action_executions_encounter_id (encounter_id).

## Alembic revision register

| Migration | Revision declarations | Purpose |
| --- | --- | --- |
| backend/alembic/versions/05f428eb011a_create_encounters_table.py | '05f428eb011a' -> 'ede1e2f1315a' | create encounters table |
| backend/alembic/versions/27a2751926f7_create_audit_events_table.py | '27a2751926f7' -> '832786e756df' | create audit_events table |
| backend/alembic/versions/3e8b5c1d9a47_create_patient_files_table.py | "3e8b5c1d9a47" -> "9d4f2a71c0b3" | create patient_files table |
| backend/alembic/versions/5a1f8c3b7d29_create_counselling_sessions_table.py | "5a1f8c3b7d29" -> "7c2d9e4a1b68" | create counselling_sessions table |
| backend/alembic/versions/7c2d9e4a1b68_create_billing_tables.py | "7c2d9e4a1b68" -> "3e8b5c1d9a47" | create billing tables (invoices, invoice_lines, payments) |
| backend/alembic/versions/80ae1f3c3521_create_intake_records_table.py | '80ae1f3c3521' -> '05f428eb011a' | create intake_records table |
| backend/alembic/versions/832786e756df_create_appointments_table.py | '832786e756df' -> 'c216a8f0e74d' | create appointments table |
| backend/alembic/versions/9d4f2a71c0b3_create_medication_records_table.py | "9d4f2a71c0b3" -> "f2a3b4c5d62c" | create medication_records table |
| backend/alembic/versions/b3037e7178dc_create_idempotency_keys_table.py | 'b3037e7178dc' -> '27a2751926f7' | create idempotency_keys table |
| backend/alembic/versions/b7c9e2d4a11a_patient_intake_sessions.py | "b7c9e2d4a11a" -> "f3b7c1a84e20" | Phase 11A: patient intake sessions. |
| backend/alembic/versions/c216a8f0e74d_create_clinical_documents_table.py | 'c216a8f0e74d' -> '80ae1f3c3521' | create clinical_documents table |
| backend/alembic/versions/c8d0f3e5b21b_patient_intake_session_version.py | "c8d0f3e5b21b" -> "b7c9e2d4a11a" | Phase 11A hardening: optimistic concurrency for patient intake sessions. |
| backend/alembic/versions/d892ee483d67_create_users_table.py | 'd892ee483d67' -> None | create users table |
| backend/alembic/versions/d9e1f4b6c31c_create_pre_visit_summaries.py | "d9e1f4b6c31c" -> "c8d0f3e5b21b" | Phase 11B: pre-visit summaries. |
| backend/alembic/versions/e1a2b3c4d51c_create_clinical_proposal_tables.py | "e1a2b3c4d51c" -> "d9e1f4b6c31c" | Phase 11C-2: clinical proposals and their immutable decision history. |
| backend/alembic/versions/e4f7a91c2b08_create_document_revisions_table.py | "e4f7a91c2b08" -> "b3037e7178dc" | create document_revisions table |
| backend/alembic/versions/ede1e2f1315a_create_patients_table.py | 'ede1e2f1315a' -> 'd892ee483d67' | create patients table |
| backend/alembic/versions/f2a3b4c5d62c_proposal_decision_reason_only_for_rejection.py | "f2a3b4c5d62c" -> "e1a2b3c4d51c" | Phase 11C-9: decision reason is only valid for a rejection. |
| backend/alembic/versions/f3b7c1a84e20_create_workflow_action_tables.py | "f3b7c1a84e20" -> "e4f7a91c2b08" | create workflow action tables |
