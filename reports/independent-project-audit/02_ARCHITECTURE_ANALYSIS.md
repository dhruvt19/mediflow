# 02 — Architecture Analysis

Reverse-engineered from source (`backend/app/main.py`, `api/v1/router.py`, `orchestration/graph.py`, `rag/*`, `frontend/app/api/**`, `frontend/proxy.ts`) and confirmed at runtime (03, 09). Planned-but-absent elements are drawn dashed and labelled **PLANNED**.

## 1. Project objectives (PRGD v2.0, Draft for Mentor Review)

Human-in-the-loop, multi-agent clinical administration platform: AI-assisted intake (FR-001), authorized record retrieval (FR-002), hybrid-RAG protocol retrieval (FR-003), AI-drafted clinical documentation with citations (FR-004), mandatory doctor review (FR-005), validated follow-up actions (FR-006), RBAC (FR-007) and a complete audit trail (FR-008), with production NFRs (TLS, SSO/MFA, 99.5 %, RPO 15 min, 500 concurrent encounters). Out of scope: autonomous diagnosis/prescribing, patient chatbot, **billing**, certification.

## 2. Actual architecture

A **modular monolith**: one FastAPI process (23 routers, ~89 routes) containing domain services, LangGraph orchestration, the RAG runtime (in-process embedding + cross-encoder models), an in-process MCP gateway, and an SQLite-backed usage-control store; a Next.js 16 frontend that talks to the API only through server-side route handlers (backend-for-frontend); PostgreSQL 16 (27 tables incl. LangGraph checkpoints), Elasticsearch 8.19 and Qdrant 1.19; one external dependency, an OpenAI-compatible LLM provider (configured: Groq `openai/gpt-oss-120b`).

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js pages / React 19]
  end
  subgraph FE["Next.js server (BFF)"]
    PX[proxy.ts cookie gate]
    RH["Route handlers /app/api/** (49)"]
    SC[Server components apiGet]
  end
  subgraph API["FastAPI modular monolith (single process)"]
    MW[Middleware: correlation id, CORS, payload limits, traffic quotas]
    R[API v1 routers]
    SVC[Domain services + repositories]
    ORCH[LangGraph GraphRuntime]
    RAG[RagRuntime: bge-small embed + MiniLM rerank]
    LLM[OpenAI-compatible LLM client + grounding]
    MCP[MCP gateway - no production caller]
    TQ[(SQLite quota store)]
  end
  PG[(PostgreSQL 16: domain + audit + checkpoints)]
  ES[(Elasticsearch 8.19 BM25)]
  QD[(Qdrant 1.19 vectors 384d)]
  PROV[[LLM provider - Groq]]
  IDP[[PLANNED: Cognito OIDC/MFA]]:::planned
  OBS[[PLANNED: central logs/metrics/alerts]]:::planned
  UI -->|httpOnly cookie| PX --> RH & SC
  RH & SC -->|Bearer JWT, server-side| MW --> R --> SVC --> PG
  R --> ORCH --> SVC
  ORCH --> RAG --> ES & QD
  ORCH --> LLM --> PROV
  LLM --> TQ
  MW --> TQ
  MCP -.-> SVC
  IDP -.-> API
  API -.-> OBS
  classDef planned stroke-dasharray: 5 5,color:#888
```

## 3. Frontend-to-backend communication

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js BFF (route handler)
  participant A as FastAPI
  B->>N: POST /api/workflows (cookie mediflow_access_token, Idempotency-Key)
  N->>N: read httpOnly cookie, enforce timeout, no Origin check (AUD-017)
  N->>A: POST /api/v1/workflows (Authorization: Bearer JWT, Idempotency-Key)
  A-->>N: 201 JSON | typed error envelope {error_code, message, correlation_id}
  N-->>B: same status + validated envelope
  Note over N,A: Client IP is NOT forwarded, so login throttling is per BFF host (AUD-009)
```

The frontend never exposes the JWT to browser JavaScript (verified). Types in `frontend/lib/types.ts` are hand-maintained; the static contract check found no current mismatches across 49 handlers, but nothing prevents drift (AUD-031).

## 4. Database interactions

```mermaid
erDiagram
  USERS ||--o{ ENCOUNTERS : "assigned_doctor"
  PATIENTS ||--o{ ENCOUNTERS : has
  ENCOUNTERS ||--o{ INTAKE_RECORDS : has
  ENCOUNTERS ||--o{ CLINICAL_DOCUMENTS : has
  CLINICAL_DOCUMENTS ||--o{ DOCUMENT_REVISIONS : versions
  PATIENTS ||--o{ APPOINTMENTS : has
  USERS ||--o{ APPOINTMENTS : "doctor (EXCLUDE overlap)"
  PATIENTS ||--o{ PATIENT_INTAKE_SESSIONS : interview
  PATIENTS ||--o{ PRE_VISIT_SUMMARIES : ai
  PATIENTS ||--o{ CLINICAL_PROPOSALS : ai
  CLINICAL_PROPOSALS ||--o{ PROPOSAL_DECISIONS : decided
  ENCOUNTERS ||--o{ WORKFLOW_ACTION_EXECUTIONS : actions
  PATIENTS ||--o{ PATIENT_FILES : blobs-on-disk
  PATIENTS ||--o{ INVOICES : billing-out-of-scope
  INVOICES ||--o{ INVOICE_LINES : has
  INVOICES ||--o{ PAYMENTS : has
  AUDIT_EVENTS }o--|| USERS : actor
  IDEMPOTENCY_KEYS }o--|| USERS : "not scoped (AUD-040)"
```

Mutations run through `IdempotencyService.run` (placeholder + domain write + audit + stored response in one transaction). LangGraph checkpoints live in the same database (separate tables/schema). Audit immutability is enforced by a trigger for UPDATE/DELETE (TRUNCATE not covered — AUD-039).

## 5. AI and RAG pipeline (as implemented)

```mermaid
flowchart TD
  S([POST /workflows]) --> IN[intake node: load intake record]
  IN -->|missing| F([failed])
  IN --> RR[records_retrieval node: RBAC-scoped Postgres reads]
  RR --> KQ[knowledge node: LLM generates search query]
  KQ --> HY{{Hybrid retrieval}}
  HY --> SEM[Qdrant semantic top-k] & LEX[Elasticsearch BM25 top-k]
  SEM & LEX --> RRF[RRF fusion k=60] --> RER[Cross-encoder rerank]
  RER --> EVD[evidence_found = any passage<br/>NO relevance threshold - AUD-003]
  EVD --> DOC[documentation node: LLM JSON-schema draft]
  DOC --> GR[grounding: split_claims + fact assertion + citation check<br/>destroys supported content - AUD-001]
  GR --> HR{{human_review interrupt - checkpointed}}
  HR -->|approve| WA[workflow_action node = MOCK]
  WA --> CD[(ClinicalDocument status=drafted)]
  HR -->|reject+regenerate ≤2| DOC
  HR -->|reject| X([rejected])
  CD -.-> ACT[Separate Workflow Action API: appointments / tasks / comm drafts]
```

Other AI features outside the graph: AI intake interview (question wording + answer extraction with deterministic fallbacks), pre-visit summary (LLM narrative + fact grounding), clinical proposals (LLM + assertion lexicon). There is **no** OCR, PDF text extraction, VLM or streaming. The knowledge corpus is 20 synthetic Markdown SOPs (43 chunks).

## 6. Authentication and authorization flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next.js /api/auth/login
  participant A as FastAPI /auth/login
  participant T as Traffic middleware
  B->>N: email + password
  N->>A: form POST (from BFF IP)
  A->>T: login quota 10/min per client IP (BFF IP - AUD-009)
  A->>A: bcrypt verify, issue HS256 JWT (30 min, sub+role)
  A-->>N: access_token
  N-->>B: Set-Cookie httpOnly SameSite=Lax
  Note over A: Every route: get_current_user -> require_role/admin/doctor -> service-level scope (assigned_doctor_id) -> 404 non-disclosing
  Note over A: /auth/register is PUBLIC and creates active doctors (AUD-006)
```

## 7. End-to-end request lifecycle (AI draft)

```mermaid
sequenceDiagram
  participant D as Doctor (browser)
  participant N as BFF
  participant A as API + LangGraph
  participant P as Postgres
  participant R as ES+Qdrant
  participant L as LLM provider
  D->>N: Generate AI draft
  N->>A: POST /workflows
  A->>P: authorize encounter, reserve idempotency key
  A->>L: query generation (lease reserved in SQLite)
  A->>R: hybrid search + rerank (in-process models)
  A->>L: documentation draft (JSON schema)
  A->>A: grounding / citation validation
  A->>P: checkpoint (interrupt at human_review), revision, audit
  A-->>D: 201 waiting_for_human_review (6-38 s)
  D->>A: resume approve
  A->>P: ClinicalDocument drafted + audit
  D->>A: submit -> finalize (doctor only)
```

## 8. Intended vs implemented — inconsistencies

| Topic | Documented intent | Implemented reality |
|---|---|---|
| Agent deployment (NFR-010) | Independently deployable agents | In-process nodes in one FastAPI process |
| Workflow action (FR-006) | Agent proposes, backend validates/executes | Graph node is a mock; a separate deterministic Action API executes; no alternative-slot proposal |
| FR-005 approval | Approve → Finalized | Approve → `drafted`; finalize is an explicit later step (ADR-S0-002) |
| MCP tool integration | Agents use MCP tools | Gateway implemented, no production caller |
| Identity (NFR-006) | Hospital SSO/OIDC + MFA (Cognito selected) | Local passwords + HS256 JWT; open self-registration |
| Scope | Billing out of scope | Full billing module shipped |
| Observability (NFR-011/012) | Dashboards, centralized logs | Per-process `/metrics`, JSON logs without message text |
| Data platform | Managed, backed-up, PITR | Local Docker volumes; manual backup procedures |

## 9. Assessment

Layering is clean (routers → services → repositories; graph nodes thin; RAG behind protocols), dependency injection is explicit, and configuration is centralised. Main architectural weaknesses: synchronous AI work on request threads and inside DB transactions, CPU-bound models inside the API process, a single-host SQLite quota store on the hot path, and a grounding layer that is complex (≈3.7k lines in `app/llm`, 1.3k in `fact_assertion.py`) yet loses valid content. The evaluation package (17.7k lines) is larger than the AI runtime it evaluates.
