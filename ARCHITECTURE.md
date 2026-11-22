# MediFlow architecture update — 19 November 2026

The Next.js 16.4.6 standalone runtime serves the browser and proxies same-origin requests into FastAPI. The API validates JWT and role/record access. PostgreSQL holds clinical state and scoped LangGraph checkpoints. In-process agents read records and hybrid retrieval results; the OpenAI-compatible provider is a separate boundary. Grounding validates outputs and pauses for human review. The graph action node remains a mock; the reviewed UI dispatches real permitted actions through its separate authenticated API.

The following deployment diagram supersedes the original deployment description. The earlier system, communication, relationships, authentication, retrieval and orchestration diagrams remain a baseline. Their execution limits are superseded by the current test report.

```mermaid
flowchart LR
    Browser --> Next[Non-root Next.js container]
    Next --> API[Non-root FastAPI container]
    API --> DB[(Disposable PostgreSQL)]
    API --> Qdrant[(Disposable Qdrant)]
    API --> Search[(Authenticated disposable Elasticsearch)]
    API -. provider disabled during disposable smoke .-> Provider[OpenAI-compatible provider]
    Operator --> Ready[Health, readiness, metrics]
    Ready --> API
    GitHub[GitHub required checks] -. hosted run pending .-> Review[Reviewed release commit]
    Shared[(Shared Elasticsearch 9200)] -. rollout pending .-> Migration[Restore and TLS plan]
```

Both app images were verified in the disposable environment. Port bindings there are loopback. The process metrics endpoint serves a single process snapshot. Observability export and production deployment topology were not demonstrated.

## Historical architecture — 17 November 2026


# MediFlow architecture

Reconstructed from the current working tree on 17 November 2026. Diagrams describe the code that is present. A line in a diagram is not evidence that the path was executed this session.

## Technology stack

| Layer | What is installed and referenced |
|---|---|
| Frontend | Next.js 16.4.3, React 19.2.8, TypeScript 5.7, Vitest 5 |
| Backend | FastAPI 0.162.x, Starlette 1.3.x, Uvicorn 0.54.x, Python 3.12.2 |
| ORM and migrations | SQLAlchemy 2.0, Alembic 1.13, psycopg 3 |
| Database | PostgreSQL 16.15, seen on ports 5545 and 5543 |
| Auth | bcrypt passwords, PyJWT HS256, httpOnly session cookie in the frontend |
| Orchestration | LangGraph 1.2 with `langgraph-checkpoint-postgres` |
| Retrieval | Qdrant v1 client 1.19 and Elasticsearch 8.19, local sentence-transformers |
| LLM | OpenAI-compatible HTTP client. Configured provider is Groq, model `openai/gpt-oss-120b`. `FakeLlmClient` is the test boundary |
| Agents | In-process documentation and knowledge agents. MCP tools are in-process reads |
| Tests | pytest 9, Vitest, Ruff, Pylint configured |
| Deploy | Root `docker-compose.yml` for Postgres, Qdrant, Elasticsearch, and SonarQube only. No application Dockerfile and no CI workflow |

## 1. System

```mermaid
flowchart LR
  Browser[Browser] --> Next[Next.js 16]
  Next -->|HTTP proxy cookie| API[FastAPI /api/v1]
  API --> PG[(PostgreSQL)]
  API --> Graph[LangGraph runtime]
  Graph --> PG
  Graph --> RAG[Hybrid RAG]
  RAG --> Qdrant[(Qdrant)]
  RAG --> ES[(Elasticsearch)]
  Graph --> LLM[OpenAI-compatible LLM]
  API --> Actions[Workflow action API]
  Actions --> PG
  API --> MCP[In-process MCP reads]
  MCP --> PG
```

The graph's workflow-action node does not call the Workflow Action API. That API is a separate authorized route.

## 2. Frontend to backend

```mermaid
sequenceDiagram
  participant UI as React page
  participant Proxy as Next route handler
  participant API as FastAPI
  UI->>Proxy: same-origin fetch
  Proxy->>API: bearer token from httpOnly cookie
  API-->>Proxy: JSON
  Proxy-->>UI: JSON or transport error
```

`frontend/proxy.ts` only checks that a session cookie exists. `getCurrentUser()` asks `GET /api/v1/users/me`. Invalid or unreachable backends do not silently become an anonymous dashboard: the login page shows a transport alert, and a dashboard layout failure is handled by `app/error.tsx`.

## 3. Clinical data

Alembic head on both inspected databases is `5a1f8c3b7d29`. The recovery database on port 5545 has the clinical tables. The protected database on port 5543 does not: its non-system tables are `alembic_version` and LangGraph checkpoint tables, including the `phase12_contract_full` schema.

```mermaid
erDiagram
  USERS ||--o{ ENCOUNTERS : assigned_doctor
  PATIENTS ||--o{ ENCOUNTERS : has
  ENCOUNTERS ||--o{ INTAKE_RECORDS : has
  ENCOUNTERS ||--o{ CLINICAL_DOCUMENTS : has
  CLINICAL_DOCUMENTS ||--o{ DOCUMENT_REVISIONS : versioned_by
  PATIENTS ||--o{ APPOINTMENTS : scheduled
  PATIENTS ||--o{ MEDICATION_RECORDS : has
  PATIENTS ||--o{ PATIENT_FILES : has
  PATIENTS ||--o{ INVOICES : billed
  INVOICES ||--o{ PAYMENTS : paid_by
  PATIENTS ||--o{ COUNSELLING_SESSIONS : has
  PATIENTS ||--o{ PATIENT_INTAKE_SESSIONS : interviewed
  PATIENT_INTAKE_SESSIONS ||--o{ PRE_VISIT_SUMMARIES : summarized
  PRE_VISIT_SUMMARIES ||--o{ CLINICAL_PROPOSALS : proposes
  CLINICAL_PROPOSALS ||--o{ PROPOSAL_DECISIONS : decided
  ENCOUNTERS ||--o{ WORKFLOW_ACTION_EXECUTIONS : triggers
```

Audit events are append-only at the application layer and by a database trigger described in the Phase 2 notes. This session did not exercise that trigger.

## 4. AI path

```mermaid
flowchart TD
  Start[Start workflow] --> Intake[Read intake]
  Intake -->|missing| Failed[Failed end]
  Intake -->|present| Records[PostgreSQL record retrieval]
  Records --> Knowledge[Hybrid RAG plus knowledge agent]
  Knowledge --> Doc[Documentation agent]
  Doc --> Ground[Schema, citation, and patient grounding]
  Ground --> Review[Human review interrupt]
  Review -->|reject| Rejected[Rejected end]
  Review -->|approve| MockAction[Mock workflow-action node]
  MockAction --> Done[Completed end]
  Review -->|approve also| Draft[Draft clinical document]
  Draft --> HumanDoc[Submit, finalize, or reject in the document API]
```

Grounding withholds unsupported measurements, instructions, and conflicting patient facts. Approval persists a drafted document. Finalization is a separate human document transition. Deterministic follow-up appointments, tasks, and communication drafts go through `POST /api/v1/workflows/{id}/actions`, not through the graph node.

## 5. Authentication

```mermaid
flowchart TD
  Register[POST /auth/register] --> Doctor[Doctor account only]
  Admin[python -m app.provision_admin] --> AdminUser[Administrator]
  Login[POST /auth/login] --> JWT[JWT access token]
  JWT --> Cookie[httpOnly SameSite=Lax cookie]
  Cookie --> Routes[Dashboard proxy]
  Routes --> Me[GET /users/me]
  Me --> RBAC[Role and encounter scope in services]
```

Production and staging reject placeholder JWT secrets. Development does not. Login for an unknown email returns before `verify_password`, so response time can differ from a known account.

## 6. Agent tools

MCP is constructed in the FastAPI lifespan as `MediFlowMcpRuntime`. It is an in-process read gateway with a result limit and statement timeout. It is not a network server and it does not host independently deployed agents. Tool execution for workflow side effects is the action API, which checks approval, actor scope, and idempotency.

## 7. Deployment as it exists

```mermaid
flowchart LR
  Compose[docker-compose.yml] --> PG[Postgres 16]
  Compose --> QD[Qdrant 1.19.1]
  Compose --> ES[Elasticsearch 8.19.3]
  Compose --> Sonar[SonarQube optional]
  Dev[uvicorn and next dev] --> Compose
```

On this machine the Docker CLI could not open `dockerDesktopLinuxEngine`, while Postgres, Qdrant, and Elasticsearch were already listening. Compose is a local development file: the example database password is `change-me`, and Elasticsearch security is disabled. There is no production compose, no application image, and no `.github` workflow.

## Broken or incomplete connections

| Connection | State on 17 November 2026 |
|---|---|
| Browser to login page | Rendered. A failed sign-in showed the transport alert because the API was not started |
| Cookie-less `/dashboard` | Redirected to `/login?from=/dashboard` |
| Next.js to FastAPI | Not established. Port 8000 was closed |
| FastAPI lifespan to Postgres checkpoints | Not started. `GraphRuntime.create` calls checkpoint setup and was not invoked |
| Recovery database | Schema at head, 2 users, 2 patients, 1 encounter, 0 documents, 0 checkpoints |
| Protected test database | Listening, clinical tables absent from `public` |
| Qdrant and Elasticsearch | Ready enough to answer. 43 knowledge items in each. Elasticsearch health is yellow |
| Live LLM | A key and Groq model are configured. Live flags are false. No call was made |
