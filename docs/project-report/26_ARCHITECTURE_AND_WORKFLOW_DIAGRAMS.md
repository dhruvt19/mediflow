# Architecture and workflow diagrams

The following diagrams are source-grounded schematics and Mermaid definitions. PDF figures are readable schematic equivalents, not a claim that Mermaid was rendered by a browser engine. The complete ER source includes every extracted domain table and foreign key; the PDF overview groups them for readability. Checkpoint-library tables are outside that domain ER. Configured deployment does not assert a live topology. The use-case diagram uses a flowchart equivalent because Mermaid has no native UML use-case syntax.


## System architecture

Diagram file: `diagrams/system_architecture.mmd`.

[[FIGURE:system_architecture]]

```mermaid
flowchart TD
  N0["Staff browser"]
  N1["Next.js pages and same-origin proxy"]
  N2["FastAPI routes and dependencies"]
  N3["Domain services and repositories"]
  N4["PostgreSQL records and checkpoints"]
  N5["RAG: Qdrant plus Elasticsearch"]
  N6["Local embedding and reranker models"]
  N7["Compatible LLM HTTP provider"]
  N0 -->|"HTTPS in deployed use"| N1
  N1 -->|"bearer token"| N2
  N2 -->|"validated requests"| N3
  N3 -->|"SQL"| N4
  N3 -->|"knowledge retrieval"| N5
  N5 -->|"inference"| N6
  N3 -->|"bounded prompts"| N7
```

## Low-level component architecture

Diagram file: `diagrams/component_architecture.mmd`.

[[FIGURE:component_architecture]]

```mermaid
flowchart TD
  N0["Endpoint and auth dependencies"]
  N1["Application service"]
  N2["Repository or bounded AI service"]
  N3["SQLAlchemy or structured LLM adapter"]
  N4["PostgreSQL or provider response"]
  N5["Public schema / error handler"]
  N0 -->|"actor / DTO"| N1
  N1 -->|"authorize and validate"| N2
  N2 -->|"typed operation"| N3
  N3 -->|"bounded execution"| N4
  N4 -->|"serialize / normalize"| N5
```

## Frontend architecture

Diagram file: `diagrams/frontend_architecture.mmd`.

[[FIGURE:frontend_architecture]]

```mermaid
flowchart TD
  N0["App Router layout / page"]
  N1["Server session and data helper"]
  N2["Client form or workflow panel"]
  N3["Same-origin API proxy"]
  N4["Bounded backend transport"]
  N5["FastAPI /api/v1"]
  N0 -->|"SSR reads"| N1
  N0 -->|"interactive UI"| N2
  N2 -->|"mutation/upload"| N3
  N1 -->|"server fetch"| N4
  N3 -->|"forward token"| N4
  N4 -->|"deadline"| N5
```

## Backend architecture

Diagram file: `diagrams/backend_architecture.mmd`.

[[FIGURE:backend_architecture]]

```mermaid
flowchart TD
  N0["Middleware: correlation / payload / traffic / CORS"]
  N1["Endpoint: request/response contracts"]
  N2["Dependencies: active user, roles, DB, runtime"]
  N3["Services: authorization and domain transitions"]
  N4["Repositories / graph / RAG / LLM adapters"]
  N5["Persistence / external bounded response"]
  N0 --> N1
  N2 -->|"inject"| N1
  N1 --> N3
  N3 --> N4
  N4 --> N5
```

## API communication flow

Diagram file: `diagrams/api_communication.mmd`.

[[FIGURE:api_communication]]

```mermaid
flowchart TD
  N0["Client request with session cookie"]
  N1["Next.js proxy reads server token"]
  N2["FastAPI validates bearer token and DTO"]
  N3["Service checks resource access and current state"]
  N4["Repository performs operation / audit / idempotency"]
  N5["Public DTO or safe typed error to caller"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
```

## User interaction flow

Diagram file: `diagrams/user_interaction.mmd`.

[[FIGURE:user_interaction]]

```mermaid
flowchart TD
  N0["Staff login"]
  N1["Patient and assigned encounter"]
  N2["Typed/manual or progressive intake"]
  N3["Source-aware draft and human review"]
  N4["Accepted draft: separate document submission/finalization"]
  N5["Optional explicit local action request"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
```

## Data flow level 0

Diagram file: `diagrams/data_flow_level_0.mmd`.

[[FIGURE:data_flow_level_0]]

```mermaid
flowchart TD
  N0["Doctor / administrator"]
  N1["MediFlow application boundary"]
  N2["Operational PostgreSQL records"]
  N3["Controlled knowledge indexes"]
  N4["Compatible LLM provider"]
  N5["Opaque attachment storage"]
  N0 -->|"input / decisions"| N1
  N1 -->|"records / drafts / errors"| N0
  N1 -->|"authorized CRUD"| N2
  N1 -->|"retrieve"| N3
  N1 -->|"bounded evidence"| N4
  N1 -->|"bytes / metadata"| N5
```

## Data flow level 1

Diagram file: `diagrams/data_flow_level_1.mmd`.

[[FIGURE:data_flow_level_1]]

```mermaid
flowchart TD
  N0["Authenticate and scope actor"]
  N1["Validate intake and load patient context"]
  N2["Formulate query / retrieve knowledge"]
  N3["Generate and ground draft"]
  N4["Checkpoint human review"]
  N5["Persist accepted draft and audit"]
  N6["Explicit action gate and local handler"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
  N5 --> N6
```

## Use case equivalent

Diagram file: `diagrams/use_case.mmd`.

[[FIGURE:use_case]]

```mermaid
flowchart TD
  N0["Administrator"]
  N1["Manage patients, encounters, appointments"]
  N2["Inspect audit and operational records"]
  N3["Assigned doctor"]
  N4["Author and review clinical documents"]
  N5["Review summaries/proposals and create explicit local actions"]
  N6["Record patient history extensions"]
  N0 --> N1
  N0 --> N2
  N3 --> N4
  N3 --> N5
  N3 -->|"role and resource rules apply"| N6
```

## Draft workflow activity

Diagram file: `diagrams/activity.mmd`.

[[FIGURE:activity]]

```mermaid
flowchart TD
  N0["Start: authorize encounter/intake"]
  N1["Validate intake"]
  N2["Retrieve records and knowledge"]
  N3["Generate / validate / ground draft"]
  N4["Pause for review"]
  N5["Approve: save accepted draft"]
  N6["Reject: terminate workflow"]
  N7["Mock graph action and completion"]
  N0 --> N1
  N1 -->|"valid"| N2
  N2 --> N3
  N3 --> N4
  N4 -->|"approve"| N5
  N4 -->|"reject"| N6
  N5 --> N7
```

## Configured deployment topology

Diagram file: `diagrams/deployment_architecture.mmd`.

[[FIGURE:deployment_architecture]]

```mermaid
flowchart TD
  N0["Browser"]
  N1["Frontend container"]
  N2["Backend container: non-root API"]
  N3["PostgreSQL container and named volume"]
  N4["Qdrant and Elasticsearch containers/volumes"]
  N5["Mounted attachment/traffic state"]
  N6["External compatible provider (optional)"]
  N0 -->|"HTTP/HTTPS boundary by environment"| N1
  N1 -->|"internal backend URL"| N2
  N2 -->|"SQL/checkpoints"| N3
  N2 -->|"retrieval"| N4
  N2 -->|"local state"| N5
  N2 -->|"live calls require config"| N6
```

## RAG architecture

Diagram file: `diagrams/rag_architecture.mmd`.

[[FIGURE:rag_architecture]]

```mermaid
flowchart TD
  N0["Controlled Markdown/text corpus"]
  N1["Parse metadata and chunk with deterministic IDs"]
  N2["Local embeddings / dual index ingestion"]
  N3["Qdrant semantic candidates"]
  N4["Elasticsearch lexical candidates"]
  N5["RRF and optional cross-encoder rerank"]
  N6["Versioned top-K passages"]
  N7["Draft prompt and citation grounding"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N2 --> N4
  N3 --> N5
  N4 --> N5
  N5 --> N6
  N6 --> N7
```

## Complete domain ER diagram (source)

Diagram file: `diagrams/database_er.mmd`.

[[FIGURE:database_er]]

```mermaid
erDiagram
  appointments {
    UUID id PK
    UUID patient_id FK
    UUID doctor_id FK
    UUID encounter_id FK
    TIMESTAMP_WITH_TIME_ZONE scheduled_start
    TIMESTAMP_WITH_TIME_ZONE scheduled_end
    VARCHAR_20_ status
    VARCHAR_1000_ reason
    UUID created_by_id FK
    UUID action_execution_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  audit_events {
    UUID id PK
    UUID actor_id FK
    VARCHAR_100_ action
    VARCHAR_50_ entity_type
    UUID entity_id
    VARCHAR_20_ outcome
    JSONB event_metadata
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  clinical_documents {
    UUID id PK
    UUID encounter_id FK
    VARCHAR_30_ document_type
    VARCHAR_20_ status
    VARCHAR content
    INTEGER version
    VARCHAR_2000_ rejection_reason
    UUID authored_by_id FK
    UUID reviewed_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  clinical_proposals {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    VARCHAR_64_ kind
    VARCHAR_1000_ action
    VARCHAR_2000_ rationale
    VARCHAR_32_ grounding_verdict
    VARCHAR_32_ grounding_reason
    JSONB evidence
    JSONB evidence_refs
    JSONB conflicts
    JSONB information_gaps
    JSONB proposer
    VARCHAR_32_ status
    INTEGER version
    VARCHAR_64_ correlation_id
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  communication_drafts {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    UUID workflow_id
    UUID action_execution_id FK
    VARCHAR_40_ communication_type
    VARCHAR_200_ subject
    VARCHAR_8000_ body
    VARCHAR_20_ status
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  counselling_sessions {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    VARCHAR_255_ topic
    VARCHAR_30_ category
    VARCHAR_20_ format
    TIMESTAMP_WITH_TIME_ZONE session_date
    INTEGER duration_minutes
    UUID counsellor_id FK
    VARCHAR_4000_ summary
    VARCHAR_30_ understanding
    VARCHAR_1000_ materials_provided
    BOOLEAN follow_up_required
    VARCHAR_2000_ follow_up_notes
    UUID recorded_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  document_revisions {
    UUID id PK
    UUID workflow_id
    UUID encounter_id FK
    UUID clinical_document_id FK
    INTEGER version_number
    INTEGER generation_attempt
    VARCHAR content
    JSONB structured_payload
    VARCHAR_100_ prompt_version
    VARCHAR_200_ llm_model
    UUID source_revision_id FK
    VARCHAR_2000_ reviewer_feedback
    UUID reviewer_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  encounters {
    UUID id PK
    UUID patient_id FK
    UUID assigned_doctor_id FK
    UUID created_by_id FK
    VARCHAR_20_ status
    VARCHAR_1000_ reason
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  idempotency_keys {
    UUID id PK
    VARCHAR_255_ idempotency_key
    VARCHAR_255_ endpoint
    VARCHAR_64_ request_fingerprint
    INTEGER response_status_code
    JSONB response_body
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  intake_records {
    UUID id PK
    UUID encounter_id FK
    JSONB structured_fields
    VARCHAR_20_ validation_status
    UUID recorded_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  invoice_lines {
    UUID id PK
    UUID invoice_id FK
    VARCHAR_500_ description
    INTEGER quantity
    BIGINT unit_price_minor
    BIGINT line_total_minor
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  invoices {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    INTEGER sequence_number
    VARCHAR_20_ status
    DATE issue_date
    DATE due_date
    VARCHAR_3_ currency
    BIGINT subtotal_minor
    BIGINT tax_minor
    BIGINT total_minor
    BIGINT amount_paid_minor
    VARCHAR_2000_ notes
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  medication_records {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    VARCHAR_255_ name
    VARCHAR_100_ strength
    VARCHAR_255_ dose
    VARCHAR_50_ route
    VARCHAR_100_ frequency
    VARCHAR_500_ indication
    VARCHAR_20_ status
    DATE start_date
    DATE end_date
    UUID prescribed_by_id FK
    VARCHAR_2000_ notes
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  patient_files {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    VARCHAR_20_ category
    VARCHAR_255_ original_filename
    VARCHAR_255_ stored_filename
    VARCHAR_100_ content_type
    BIGINT size_bytes
    VARCHAR_64_ sha256
    VARCHAR_1000_ description
    UUID uploaded_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  patient_intake_sessions {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    VARCHAR_30_ status
    INTEGER version
    JSONB state
    UUID created_by_id FK
    VARCHAR_64_ correlation_id
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  patient_tasks {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    UUID workflow_id
    UUID action_execution_id FK
    VARCHAR_200_ title
    VARCHAR_4000_ description
    VARCHAR_20_ status
    TIMESTAMP_WITH_TIME_ZONE due_at
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  patients {
    UUID id PK
    VARCHAR_255_ first_name
    VARCHAR_255_ last_name
    DATE date_of_birth
    VARCHAR_20_ sex
    VARCHAR_30_ phone_number
    VARCHAR_255_ email
    VARCHAR_500_ address
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  payments {
    UUID id PK
    UUID invoice_id FK
    BIGINT amount_minor
    VARCHAR_20_ method
    VARCHAR_100_ reference
    TIMESTAMP_WITH_TIME_ZONE paid_at
    UUID recorded_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  pre_visit_summaries {
    UUID id PK
    UUID patient_id FK
    UUID encounter_id FK
    INTEGER version
    VARCHAR_32_ generation_status
    JSONB payload
    VARCHAR_64_ prompt_version
    VARCHAR_32_ assertion_lexicon_version
    VARCHAR_64_ correlation_id
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  proposal_decisions {
    UUID id PK
    UUID proposal_id FK
    INTEGER proposal_version
    VARCHAR_32_ decision
    VARCHAR_2000_ decision_reason
    VARCHAR_1000_ modification
    JSONB proposal_snapshot
    UUID decided_by FK
    TIMESTAMP_WITH_TIME_ZONE decided_at
    VARCHAR_64_ correlation_id
    TIMESTAMP_WITH_TIME_ZONE created_at
  }
  users {
    UUID id PK
    VARCHAR_255_ email
    VARCHAR_255_ password_hash
    VARCHAR_255_ full_name
    VARCHAR_20_ role
    BOOLEAN is_active
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
  }
  workflow_action_executions {
    UUID id PK
    UUID workflow_id
    UUID encounter_id FK
    UUID patient_id FK
    VARCHAR_64_ action_type
    VARCHAR_20_ status
    VARCHAR_64_ idempotency_key
    JSONB input_metadata
    JSONB result_metadata
    VARCHAR_64_ error_code
    VARCHAR_500_ error_message
    UUID created_by_id FK
    TIMESTAMP_WITH_TIME_ZONE created_at
    TIMESTAMP_WITH_TIME_ZONE updated_at
    TIMESTAMP_WITH_TIME_ZONE started_at
    TIMESTAMP_WITH_TIME_ZONE completed_at
  }
  clinical_documents o|--o{ document_revisions : "clinical_document_id"
  clinical_proposals ||--o{ proposal_decisions : "proposal_id"
  encounters o|--o{ appointments : "encounter_id"
  encounters o|--o{ clinical_proposals : "encounter_id"
  encounters o|--o{ counselling_sessions : "encounter_id"
  encounters o|--o{ invoices : "encounter_id"
  encounters o|--o{ medication_records : "encounter_id"
  encounters o|--o{ patient_files : "encounter_id"
  encounters o|--o{ patient_intake_sessions : "encounter_id"
  encounters o|--o{ pre_visit_summaries : "encounter_id"
  encounters ||--o{ clinical_documents : "encounter_id"
  encounters ||--o{ communication_drafts : "encounter_id"
  encounters ||--o{ document_revisions : "encounter_id"
  encounters ||--o{ intake_records : "encounter_id"
  encounters ||--o{ patient_tasks : "encounter_id"
  encounters ||--o{ workflow_action_executions : "encounter_id"
  invoices ||--o{ invoice_lines : "invoice_id"
  invoices ||--o{ payments : "invoice_id"
  patients o|--o{ patient_intake_sessions : "patient_id"
  patients ||--o{ appointments : "patient_id"
  patients ||--o{ clinical_proposals : "patient_id"
  patients ||--o{ communication_drafts : "patient_id"
  patients ||--o{ counselling_sessions : "patient_id"
  patients ||--o{ encounters : "patient_id"
  patients ||--o{ invoices : "patient_id"
  patients ||--o{ medication_records : "patient_id"
  patients ||--o{ patient_files : "patient_id"
  patients ||--o{ patient_tasks : "patient_id"
  patients ||--o{ pre_visit_summaries : "patient_id"
  patients ||--o{ workflow_action_executions : "patient_id"
  users o|--o{ audit_events : "actor_id"
  users o|--o{ clinical_documents : "reviewed_by_id"
  users o|--o{ document_revisions : "reviewer_id"
  users o|--o{ medication_records : "prescribed_by_id"
  users ||--o{ appointments : "created_by_id"
  users ||--o{ appointments : "doctor_id"
  users ||--o{ clinical_documents : "authored_by_id"
  users ||--o{ clinical_proposals : "created_by_id"
  users ||--o{ communication_drafts : "created_by_id"
  users ||--o{ counselling_sessions : "counsellor_id"
  users ||--o{ counselling_sessions : "recorded_by_id"
  users ||--o{ encounters : "assigned_doctor_id"
  users ||--o{ encounters : "created_by_id"
  users ||--o{ intake_records : "recorded_by_id"
  users ||--o{ invoices : "created_by_id"
  users ||--o{ medication_records : "created_by_id"
  users ||--o{ patient_files : "uploaded_by_id"
  users ||--o{ patient_intake_sessions : "created_by_id"
  users ||--o{ patient_tasks : "created_by_id"
  users ||--o{ patients : "created_by_id"
  users ||--o{ payments : "recorded_by_id"
  users ||--o{ pre_visit_summaries : "created_by_id"
  users ||--o{ proposal_decisions : "decided_by"
  users ||--o{ workflow_action_executions : "created_by_id"
  workflow_action_executions o|--o{ appointments : "action_execution_id"
  workflow_action_executions ||--o{ communication_drafts : "action_execution_id"
  workflow_action_executions ||--o{ patient_tasks : "action_execution_id"
```

## Class/interface diagram

Diagram file: `diagrams/class_diagram.mmd`.

[[FIGURE:class_diagram]]

```mermaid
classDiagram
  class GraphFactory {
    +build(checkpointer)
  }
  class DocumentationService {
    <<interface>>
    +generate(state)
  }
  class DocumentationAgent {
    +generate(state)
  }
  class LlmClient {
    <<interface>>
    +complete(request)
  }
  class OpenAICompatibleLlmClient {
    +complete(request)
  }
  class FakeLlmClient {
    +complete(request)
  }
  class WorkflowActionService {
    +execute(workflow_id, payload)
  }
  class ActionDispatcher {
    +dispatch(action_type, context)
  }
  class WorkflowActionHandler {
    <<interface>>
    +execute(context)
  }
  class LocalFileStorage {
    +store(stream)
  }
  class FileStorage {
    <<interface>>
    +store(stream)
  }
  GraphFactory --> DocumentationService : composes
  DocumentationService <|.. DocumentationAgent
  DocumentationAgent --> LlmClient : uses
  LlmClient <|.. OpenAICompatibleLlmClient
  LlmClient <|.. FakeLlmClient
  WorkflowActionService --> ActionDispatcher
  ActionDispatcher --> WorkflowActionHandler
  FileStorage <|.. LocalFileStorage
```

## Login and session sequence

Diagram file: `diagrams/sequence_01.mmd`.

[[FIGURE:sequence_01]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Login and session
  UI->>API: /api/v1/auth/login
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Patient and encounter registration sequence

Diagram file: `diagrams/sequence_02.mmd`.

[[FIGURE:sequence_02]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Patient and encounter registration
  UI->>API: /api/v1/patients
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Progressive intake and transfer sequence

Diagram file: `diagrams/sequence_03.mmd`.

[[FIGURE:sequence_03]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Progressive intake and transfer
  UI->>API: /api/v1/patient-intake
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Grounded AI draft and human review sequence

Diagram file: `diagrams/sequence_04.mmd`.

[[FIGURE:sequence_04]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  participant AI as LLM and retrieval
  U->>UI: Grounded AI draft and human review
  UI->>API: /api/v1/workflows
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>AI: Bounded authorized evidence
  AI-->>S: Candidate JSON
  S->>S: Schema, grounding and safety checks
  S->>DB: Persist graph checkpoint
  S-->>UI: Review interrupt / draft
  U->>UI: Explicit human decision
  UI->>API: Resume request
  API->>S: Reauthorize and resume
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Bounded regeneration sequence

Diagram file: `diagrams/sequence_05.mmd`.

[[FIGURE:sequence_05]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  participant AI as LLM and retrieval
  U->>UI: Bounded regeneration
  UI->>API: /api/v1/workflows
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>AI: Bounded authorized evidence
  AI-->>S: Candidate JSON
  S->>S: Schema, grounding and safety checks
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Manual document finalization sequence

Diagram file: `diagrams/sequence_06.mmd`.

[[FIGURE:sequence_06]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Manual document finalization
  UI->>API: /api/v1/clinical-documents
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Explicit follow-up action sequence

Diagram file: `diagrams/sequence_07.mmd`.

[[FIGURE:sequence_07]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Explicit follow-up action
  UI->>API: /api/v1/workflows
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Pre-visit summary and proposal review sequence

Diagram file: `diagrams/sequence_08.mmd`.

[[FIGURE:sequence_08]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  participant AI as LLM and retrieval
  U->>UI: Pre-visit summary and proposal review
  UI->>API: /api/v1/pre-visit-summaries
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>AI: Bounded authorized evidence
  AI-->>S: Candidate JSON
  S->>S: Schema, grounding and safety checks
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## File upload and download sequence

Diagram file: `diagrams/sequence_09.mmd`.

[[FIGURE:sequence_09]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  participant Store as Local file store
  U->>UI: File upload and download
  UI->>API: /api/v1/patients
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>Store: Bounded opaque byte stream
  Store-->>S: Hash, size and stored identity
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Invoice and payment sequence

Diagram file: `diagrams/sequence_10.mmd`.

[[FIGURE:sequence_10]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Invoice and payment
  UI->>API: /api/v1/invoices
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```

## Medication/counselling recording sequence

Diagram file: `diagrams/sequence_11.mmd`.

[[FIGURE:sequence_11]]

```mermaid
sequenceDiagram
  actor U as Staff
  participant UI as Next.js UI and proxy
  participant API as FastAPI
  participant S as Application service
  participant DB as PostgreSQL
  U->>UI: Medication/counselling recording
  UI->>API: /api/v1/medication-records
  API->>S: Validate DTO and current actor
  S->>S: Scope parent and validate state
  S->>DB: Scoped reads and permitted transactional writes
  DB-->>S: Record / state
  S-->>API: Public result or typed error
  API-->>UI: HTTP contract
  UI-->>U: Visible result; no implied external delivery
```
