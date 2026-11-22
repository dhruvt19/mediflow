# Reconstructed architecture

Source of truth: current local source and runtime probes on 19 November 2026. Diagrams describe wiring; arrows are not claims of production verification.

## 1 High-level system

```mermaid
flowchart LR
 U[Doctor / administrator browser] --> N[Next.js App Router]
 N --> B[Server-rendered pages and API BFF]
 B --> F[FastAPI modular monolith]
 F --> S[Authorized domain services]
 S --> P[(PostgreSQL)]
 F --> G[LangGraph persistent runtime]
 G --> P
 G --> K[Knowledge query agent]
 K --> R[Hybrid RAG]
 R --> Q[(Qdrant)]
 R --> E[(Elasticsearch BM25)]
 R --> M[BGE encoder and cross-encoder]
 K --> L[OpenAI-compatible Groq / configured provider]
 G --> D[Documentation agent and grounding]
 D --> L
 F --> MCP[In-process MCP read gateway]
 S --> FS[Local attachment storage]
 F --> T[(Host-local SQLite quotas)]
```

## 2 Frontend and backend

```mermaid
sequenceDiagram
 participant U as Browser
 participant N as Next.js BFF
 participant A as FastAPI
 participant P as PostgreSQL
 U->>N: Login / form mutation
 N->>A: Validated transport + token / idempotency key
 A->>P: Resolve user and scoped domain mutation
 A->>P: Audit event and replay response in transaction
 P-->>A: Commit
 A-->>N: Typed response or safe error
 N-->>U: httpOnly session / rendered record / visible error
```

The browser does not directly hold a JavaScript-readable access token. Server transport has body-read deadlines. UI patient creation and persistence were observed across this chain. Next.js strict types and 209 component/transport tests pass; not every route was browsed.

## 3 Database relationships

```mermaid
erDiagram
 USERS ||--o{ ENCOUNTERS : assigned_doctor
 USERS |o--o{ AUDIT_EVENTS : optional_actor
 PATIENTS ||--o{ ENCOUNTERS : has
 ENCOUNTERS ||--o{ INTAKE_RECORDS : captures
 ENCOUNTERS ||--o{ CLINICAL_DOCUMENTS : contains
 ENCOUNTERS ||--o{ DOCUMENT_REVISIONS : versions_before_approval
 CLINICAL_DOCUMENTS |o--o| DOCUMENT_REVISIONS : links_on_approval
 PATIENTS ||--o{ APPOINTMENTS : schedules
 USERS ||--o{ APPOINTMENTS : doctor
 PATIENTS ||--o{ PATIENT_FILES : attaches
 PATIENTS ||--o{ MEDICATION_RECORDS : records
 PATIENTS ||--o{ PRE_VISIT_SUMMARIES : summarizes
 PATIENTS ||--o{ CLINICAL_PROPOSALS : proposes
 CLINICAL_PROPOSALS ||--o{ PROPOSAL_DECISIONS : reviews
 PATIENTS |o--o{ PATIENT_INTAKE_SESSIONS : optionally_identifies
 ENCOUNTERS ||--o{ WORKFLOW_ACTION_EXECUTIONS : executes
 PATIENTS ||--o{ PATIENT_TASKS : follows_up
 PATIENTS ||--o{ COMMUNICATION_DRAFTS : drafts
 PATIENTS ||--o{ INVOICES : bills
 INVOICES ||--o{ PAYMENTS : records
```

This is the principal domain relationship view, not a complete generated physical schema. Foreign keys, unique constraints, document optimistic versions, appointment exclusion constraints and append-only audit triggers are implemented. Idempotency records and LangGraph checkpoint tables are additional infrastructure tables. Alembic owns domain schema; LangGraph owns checkpoint setup. Protected port 5543 must never receive ordinary migrations or schema-reset pytest fixtures. Acceptance used the separately identity-guarded 5560 database; stack migration used the ownership/cluster-guarded 5565 database. Attachment bytes are outside PostgreSQL and are not transactionally atomic (A10).

## 4 Actual AI and RAG pipeline

```mermaid
flowchart TD
 C[Versioned synthetic Markdown/text corpus] --> X[Frontmatter parsing and path checks]
 X --> CH[Deterministic chunks and IDs]
 CH --> EMB[BGE normalized embeddings]
 EMB --> Q[(Qdrant)]
 CH --> ES[(Elasticsearch)]
 EN[Authorized encounter / intake records] --> K[LLM structured search query]
 K --> SR[Semantic retrieval]
 K --> LR[BM25 retrieval]
 Q --> SR
 ES --> LR
 SR --> RRF[Reciprocal rank fusion]
 LR --> RRF
 RRF --> CE[Cross-encoder rerank]
 CE --> CTX[Passages with source IDs and metadata]
 CTX --> DA[LLM structured draft]
 EN --> DA
 DA --> VAL[Schema, patient fact and citation grounding]
 VAL --> HR[Human review]
 HR --> DOC[Draft persistence then explicit submit/finalize]
```

Semantic and lexical retrieval are executed sequentially in HybridRetriever, despite PRGD's parallel-search description. Both backends are required for hybrid retrieval; failures are explicit. Models load lazily. Real service-chain smoke passed with synthetic inputs, but the original operator quota is blocked and the disposable container has no real provider credential. Uploaded patient attachments remain opaque bytes and are not automatically ingested into hospital knowledge. RAG supports controlled .md/.txt corpus parsing, not arbitrary PDF/OCR ingestion. No claim of clinical validation follows from synthetic tests.

## 5 Authentication and authorization

```mermaid
flowchart LR
 PW[Email and password] --> BC[bcrypt verification]
 BC --> JWT[Signed bounded JWT]
 JWT --> CK[Next httpOnly SameSite cookie]
 CK --> BF[BFF Authorization Bearer]
 BF --> V[JWT validation plus active user DB lookup]
 V --> RO[Doctor/admin role check]
 RO --> SC[Patient/encounter assignment scope]
 SC --> OP[Domain operation]
 SC --> DENY[Non-disclosing denial and applicable audit]
```

The route proxy is a UI convenience, not the authorization authority. Backend roles and current DB user state are authoritative. Hospital OIDC/SSO/MFA is not implemented in the inspected application.

## 6 Orchestration and tool boundary

```mermaid
flowchart TD
 ST[Start workflow] --> IN[Intake lookup]
 IN --> RR[Real PostgreSQL records retrieval]
 RR --> KR[Knowledge retrieval agent]
 KR --> DD[Documentation agent]
 DD --> PA[Durable human-review interrupt]
 PA -->|reject| RJ[Rejected terminal]
 PA -->|bounded regenerate| DD
 PA -->|approve| DR[Persist drafted clinical document]
 DR --> MOCK[Mock workflow-action graph node]
 MOCK --> END[Graph completed]
 HUMAN[Separate explicit authorized request] --> GATE[Review and action policy gate]
 GATE --> REAL[Deterministic action API]
 REAL --> TASK[Task / appointment / communication draft]
 MCP[Closed MCP read registry] --> DS[Existing authorized domain services]
```

Graph completion does not prove a real action executed. The real API is separate and guarded/idempotent. MCP has actual SDK/gateway code and closed read tools, but the clinical graph is not an autonomous LLM-selected MCP mutation loop. That is a deliberate safety/phase boundary.

## 7 Tested deployment

```mermaid
flowchart LR
 HOST[Local browser] -->|loopback 3006| FE[Non-root Next container]
 FE -->|private Docker network| API[Non-root FastAPI container 8086]
 API --> DB[(Owned PostgreSQL 5565)]
 API --> SQ[(Persistent host-local SQLite quota)]
 API --> ES[(Authenticated Elasticsearch 9266)]
 API --> Q[(Qdrant 6366: collection missing)]
 API -. missing key and models .-> AI[Real generation unavailable]
 OLD[Pre-existing shared services] --> OE[9200/6333 anonymous and all-interface]
```

Both images rebuilt from current source and started. The isolated stack was stopped after verification with volumes retained. Older shared services were not restarted or reconfigured. The image lacks default corpus/evaluation assets and the pyproject.toml version resource (A05/A06). Remote release, TLS termination, central observability and backup recovery were not deployed or verified.
