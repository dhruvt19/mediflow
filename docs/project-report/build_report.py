"""Create the documentation knowledge base and a paginated, source-grounded PDF."""
import ast
import hashlib
import html
import json
import re
import subprocess
import textwrap
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
INV=json.loads((OUT/'evidence/source-inventory.json').read_text(encoding='utf-8'))
API=json.loads((OUT/'evidence/openapi.json').read_text(encoding='utf-8'))
DB=json.loads((OUT/'evidence/database-metadata.json').read_text(encoding='utf-8'))
VERS=json.loads((OUT/'evidence/installed-versions.json').read_text(encoding='utf-8'))
PY={x['path']:x for x in INV['python']}
DOCS=[]

def ref(path,symbol=None):
    item=PY.get(path)
    line=1
    if symbol and item:
        for s in item['symbols']:
            if s['name']==symbol: line=s['line']; break
            for m in s.get('methods',[]):
                if m['name']==symbol: line=m['line']; break
    return f'`{path}:{line}`'+(f' ({symbol})' if symbol else '')

def table(headers,rows):
    def clean(x): return str(x).replace('|',' / ').replace('\n',' ')
    return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+['| '+' | '.join(clean(c) for c in r)+' |' for r in rows])+'\n'

def add(name,title,text):
    content=f'# {title}\n\n'+text.strip()+'\n'
    (OUT/name).write_text(content,encoding='utf-8')
    DOCS.append((name,title,content))

OVERVIEW='''MediFlow is a clinician-facing healthcare workflow and documentation application. Its browser interface coordinates patient records, encounters, progressive intake, appointments, AI-assisted drafts, human review, explicit local follow-up actions, and patient record extensions. PostgreSQL is the authoritative store for operational records. A separate knowledge corpus is indexed in Qdrant and Elasticsearch; authorized patient context is retrieved from relational records rather than placed in the general knowledge index.

The implementation is a modular monolith: Next.js provides the user interface and browser-facing proxy routes; FastAPI exposes the versioned business API; application services enforce domain rules; repositories perform persistence. A LangGraph workflow links intake validation, records retrieval, LLM-assisted knowledge querying, hybrid retrieval, drafting, and a human-review interrupt. The graph persists state through a PostgreSQL checkpointer.

The primary users implemented today are doctors and administrators. Doctors work within care/assignment boundaries and review clinical content. Administrators manage operational data and can inspect records, but role membership does not confer permission to execute a doctor's approved workflow action. There are no implemented nurse, receptionist, or patient-login roles in the role enum.

AI output is a draft or proposal. Workflow approval, document finalization, proposal decisions, and execution of a follow-up action are distinct operations. The graph's final action service remains mocked; the real local action service requires a subsequent explicit request. A stored communication draft is unsent text. An appointment is a PostgreSQL row, not a booking confirmed by an external hospital or calendar.

The repository represents an advanced synthetic engineering prototype with extensive tests, container definitions, safety guards, and accumulated audit evidence. This report verifies source contracts and a provider-free test selection. It does not establish clinical validity, institutional deployment acceptance, current shared-service hardening, or production readiness.'''

def main_narrative():
    add('01_EXECUTIVE_SUMMARY.md','Executive summary',OVERVIEW+'''

## Evidence snapshot

The source inventory records 897 relevant files after excluding dependency installations, build output, caches, private state and bulk audit archives. It parses 513 Python files without syntax errors and records 170 frontend source/style/configuration files. It identifies 30 page components, 89 backend operations across 70 URL paths, and 22 SQLAlchemy domain tables. These counts describe the inspected checkout, including pre-existing uncommitted changes; they are not counts from the last commit alone.

Fresh validation on 21 November 2026: the guarded offline runner completed with 1,395 passing tests, one explicitly deselected database-only case, and a separate 14 passing guards. Frontend validation completed with 209 passing tests in 12 files, successful TypeScript checking, and successful ESLint. No live LLM, model download, migration, application startup, database write, Docker operation, or external message was required.

The principal academic contribution is the integration of typed generation, hybrid evidence retrieval, deterministic grounding, durable review checkpoints, explicit action authorization, transactional audit records, and concurrency protection. Potential time savings and clinical benefit remain hypotheses until measured in a suitable study. No arbitrary overall completion percentage is assigned.

Evidence: `backend/app/main.py`, `backend/app/orchestration/graph.py`, `backend/app/services/workflow_action_service.py`, `backend/app/models/enums.py`, and the fresh logs under `docs/project-report/evidence/`.
''')
    add('02_PROJECT_INTRODUCTION.md','Project introduction',OVERVIEW+'''

## Background and motivation

The code addresses the practical coordination problem of turning a visit's intake and existing records into attributable documentation and deliberate follow-up work. Patient identity, past encounters, current symptoms, guideline passages, draft revisions, and decisions are represented separately. This separation matters because a plausible sentence is not equivalent to a recorded patient fact, and generation must not silently become a clinical or administrative action.

MediFlow makes these transitions explicit. Typed input is validated; scoped records form the patient context; retrieved knowledge retains document/chunk identifiers; the model returns a structured draft; grounding checks compare claims against the allowed evidence; the clinician reviews the result. Human review persists an accepted draft through a service boundary, while the ordinary clinical-document state machine controls submission and finalization.

The repository does not establish the author's personal reasons for starting the project. The motivation above is an interpretation of the implemented workflows, not a historical account or a measured statement about a particular hospital. Source: `backend/app/services/documentation_agent.py`, `backend/app/services/records_retrieval_service.py`, `backend/app/llm/grounding.py`, and `backend/app/services/clinical_document_service.py`.
''')
    add('03_PROBLEM_STATEMENT_OBJECTIVES.md','Problem statement and objectives','''## Academic problem statement

How can a healthcare documentation application combine structured patient records and a versioned knowledge corpus to produce useful draft documentation while preserving source attribution, access boundaries, durable human review, and deliberate execution of subsequent work?

The technical problem is broader than text generation. Patient context must be scoped to the caller; retrieved passages must remain identifiable; malformed or unsupported model output must be rejected or marked insufficient; decisions must survive process interruption; duplicate requests must not create duplicate actions; concurrent edits and payments must preserve invariants. A workflow that solves only generation leaves these integration problems unresolved.

## Primary objectives

1. Maintain structured patients, encounters, intake records, appointments and clinical documents with role and assignment checks.
2. Build a bounded evidence package from authorized records and controlled knowledge sources.
3. Produce schema-validated drafts and proposals with deterministic evidence checks.
4. Pause for review and retain recoverable workflow state and document revisions.
5. Require explicit authorization for local follow-up appointment, task, and unsent communication-draft creation.
6. Preserve traceability through idempotency, audit events, concurrency guards, and reproducible evaluation artifacts.

## Secondary and non-functional objectives

Provide role-aware screens; support resumable intake; retain medication/counselling/file/billing history; expose typed errors and bounded transport; fail clearly on unavailable dependencies; bound model calls, input sizes and retries; separate secrets and private storage from source. These objectives are implemented to different degrees and do not imply a service-level guarantee.

Performance targets, multi-host resilience, production identity federation, and clinical usefulness require separate acceptance evidence. Future research can compare retrieval strategies, quantify evidence faithfulness and insufficiency detection, and study clinician editing burden. These are proposed studies rather than reported outcomes.

Evidence: `backend/app/core/config.py`, `backend/app/core/traffic.py`, `backend/app/services/idempotency_service.py`, `backend/app/evaluation/`, and the service modules indexed in section 12.
''')
    add('04_REQUIREMENTS_AND_SCOPE.md','Requirements and scope','''## Functional requirements and traceability

The eight main requirement families in `REQUIREMENTS_TRACEABILITY.md` cover intake, authorized records retrieval, knowledge retrieval, document drafting, human review, explicit workflow actions, access control, and auditability. The current implementation also exposes pre-visit summaries, clinical proposals, medication history, attachments, counselling and billing. The detailed source inventories in sections 10-13 describe their actual contracts.

## Current boundaries

Two staff roles are implemented. A patient is a managed record, not an authenticated patient portal user. Care-relationship rules apply to patient context; encounter-assignment rules apply to encounter-specific clinical work. Manual clinical-document types include SOAP note, consultation summary and referral letter, while the inspected workflow draft request explicitly asks for a SOAP note. Supporting an enum value does not prove every AI generation path supports that document type.

Patient attachments are opaque bounded blobs. Their presence does not implement OCR, multimodal understanding, PDF extraction, or automatic incorporation into patient facts. No source implementation of speech capture, speech recognition, text-to-speech, computer-vision inference, or VLM processing was identified. Progressive intake uses text and optional LLM interpretation of answers; it is not evidence of a voice assistant.

Billing records invoices and payments in integer minor units. It has no payment-gateway or insurance-claims integration. Local appointments have no verified external calendar synchronization. Communication output is stored as an unsent draft. Autonomous diagnosis, prescribing and treatment execution are outside the demonstrated system boundary.

## Requirements for running and validating

Python requires >=3.11 by the backend manifest; the current local interpreter used by the existing virtual environment is Python 3.12. The project provides a pinned Python version file and a Node version file, Linux runtime constraints, Docker images and frontend package lock. PostgreSQL must support the migrations, JSONB, advisory locks and `btree_gist` appointment exclusions. Qdrant and Elasticsearch are required for the real hybrid retrieval path. Local sentence-transformer model artifacts must exist before offline inference can work.

An LLM credential, compatible base URL, selected model, outbound permission and usage-control configuration are prerequisites for live generation. Unit tests deliberately use fake clients. CPU, RAM, disk, latency and concurrency capacity have not been benchmarked in this report; fixed minimum hardware numbers would be unsupported. Memory must account for both the embedding model and cross-encoder in addition to the web services and search engines.

## Feasibility and comparison

A manual-entry application can preserve records without model uncertainty but requires users to assemble and write context themselves. A generation-only assistant can draft text but needs additional access, persistence, attribution and review controls to become a record workflow. MediFlow combines those controls inside its own application. This is an architectural comparison of approaches, not a claim that named commercial systems lack them.

Technical feasibility is supported by source contracts and passing isolated tests. Operational feasibility on the intended production host, clinical usability, economic return, regulatory suitability, and organization-wide adoption remain unverified. Historical release documents contain superseded and current statements together; their scores and approvals are not adopted as this report's independent findings.
''')

def technology():
    mapping={
    'fastapi':('API framework','backend/app/main.py','Routes, dependency injection, OpenAPI'),
    'starlette':('ASGI foundation','backend/app/core/middleware.py','Request/response and middleware infrastructure'),
    'uvicorn':('ASGI server','backend/docker-entrypoint.sh','Runs the FastAPI application'),
    'sqlalchemy':('ORM','backend/app/models/; backend/app/repositories/','Relational models, sessions, queries and locking'),
    'alembic':('Migrations','backend/alembic/','Versioned relational schema'),
    'psycopg':('PostgreSQL driver','backend/app/db/session.py','Database access for ORM and checkpoint infrastructure'),
    'pydantic':('Validation','backend/app/schemas/; backend/app/llm/schemas.py','Typed requests, output contracts and field validation'),
    'pydantic-settings':('Configuration','backend/app/core/config.py','Environment-backed settings with validators'),
    'PyJWT':('Authentication','backend/app/security/jwt.py','Signs and validates access tokens'),
    'bcrypt':('Password hashing','backend/app/security/password.py','Hashes passwords and verifies supplied passwords'),
    'python-multipart':('Request parsing','backend/app/api/v1/endpoints/auth.py; patient_files.py','Form login and multipart upload parsing'),
    'httpx':('HTTP transport','backend/app/llm/client.py','Compatible chat completion calls and test clients'),
    'langgraph':('Workflow orchestration','backend/app/orchestration/graph.py','Typed graph, branching and review interrupt'),
    'langgraph-checkpoint-postgres':('Workflow persistence','backend/app/orchestration/runtime.py','Durable graph checkpoints'),
    'psycopg-pool':('Connection management','backend/app/orchestration/runtime.py','Owns checkpoint connection pool'),
    'qdrant-client':('Vector search client','backend/app/rag/infrastructure/qdrant_repository.py','Semantic knowledge retrieval and ingestion'),
    'elasticsearch':('Lexical search client','backend/app/rag/infrastructure/elasticsearch_repository.py','BM25-style lexical branch and index administration'),
    'sentence-transformers':('Local model inference','backend/app/rag/embeddings.py; reranker.py','Dense embedding and cross-encoder inference'),
    'mcp':('Tool protocol','backend/app/mcp/server.py','Read-only in-process capability interface'),
    'sse-starlette':('Protocol transport dependency','backend/pyproject.toml','Declared support for MCP ecosystem; no clinical SSE stream established'),
    'pytest':('Tests','backend/tests/; backend/phase12_e2e/','Unit, integration and guard verification'),
    'pytest-cov':('Test tooling','backend/pyproject.toml','Declared coverage plugin; no fresh coverage percentage measured'),
    'python-dotenv':('Development configuration','backend/pyproject.toml; test configuration','Environment-file support in development/test dependencies'),
    'setuptools':('Build tooling','backend/pyproject.toml','Declared Python package build backend'),
    'ruff':('Static quality','backend/pyproject.toml','Lint and formatting checks'),
    'pylint':('Static analysis','backend/pyproject.toml; backend/pylint-baseline.json','Deeper static analysis and baseline tracking'),
    'mypy':('Type checking','backend/pyproject.toml','Strict boundary types; configured file scope is limited'),
    'torch':('Model runtime','backend/app/rag/embeddings.py; reranker.py','Transitive inference runtime; not a custom training pipeline'),
    'transformers':('Model ecosystem','backend/app/rag/embeddings.py; reranker.py','Transitive tokenizer/model loading; no custom fine-tuning verified')}
    rows=[]
    for n,v in VERS.items():
        cat,path,purpose=mapping[n]
        status='Development / build' if n in {'pytest','pytest-cov','python-dotenv','setuptools','ruff','pylint','mypy'} else ('Declared / indirect' if n in {'sse-starlette','torch','transformers'} else 'Source usage verified')
        rows.append([n,v,cat,purpose,path,status])
    lock=json.loads((ROOT/'frontend/package-lock.json').read_text())
    pkg=json.loads((ROOT/'frontend/package.json').read_text())
    for group in ['dependencies','devDependencies']:
        for n,spec in pkg[group].items():
            v=lock.get('packages',{}).get('node_modules/'+n,{}).get('version',spec)
            rows.append([n,v,'Frontend' if group=='dependencies' else 'Frontend tooling',{'next':'App Router, SSR, pages and proxy routes','react':'Component rendering and hooks','react-dom':'Browser rendering','lucide-react':'UI icons','server-only':'Protect server-only modules','typescript':'Static typing','vitest':'Unit/component tests','eslint':'Linting','jsdom':'DOM test environment'}.get(n,'Typed component/test/build support'), 'frontend/package.json; imports in frontend/','Source/lock verified'])
    rows.extend([
    ['Python','>=3.11; local 3.12','Language','Backend, migrations, tests and operator scripts','backend/pyproject.toml','Active'],
    ['TypeScript / TSX','Manifest ^5.7.2; lock above','Language','Typed frontend code','frontend/app/; components/; lib/','Active'],
    ['CSS','No version','Styling','Project-defined global/component classes','frontend/app/globals.css','Active; no Tailwind dependency'],
    ['SQL / PostgreSQL','See Compose image declaration','Relational store','Transactional operational data and graph checkpoints','docker-compose.yml; compose.stage4.yml','Configured; not connected here'],
    ['SQLite','Python standard-library runtime','Local admission store','Single-host persistent traffic accounting','backend/app/core/traffic.py','Active configuration'],
    ['BAAI/bge-small-en-v1.5','Configured model identifier','Embedding model','384-dimensional semantic vectors','backend/app/core/config.py; rag/embeddings.py','Configured; real inference not rerun'],
    ['cross-encoder/ms-marco-MiniLM-L-6-v2','Configured model identifier','Reranker','Rescore candidate passages','backend/app/core/config.py; rag/reranker.py','Configured; not rerun'],
    ['Gemini-compatible endpoint','Configured default: gemini-3.8-flash','Hosted LLM','OpenAI-compatible chat-completions protocol','backend/app/core/config.py; llm/client.py','Default string only; availability not verified'],
    ['Groq / OpenCode routing','Configuration-dependent','Provider variants','Output-format/routing adapters and historical benchmarks','backend/app/llm/output_contract.py; client.py','Conditional source paths'],
    ['Docker / Compose','Definition present; engine not queried','Containers','Application images and isolated/local infrastructure','backend/Dockerfile; frontend/Dockerfile; compose.stage4.yml','Configured; not started here'],
    ['Git / GitHub Actions','Commit recorded in evidence','Version control / CI','Source history and quality/release gates','.github/workflows/','Configured; hosted state not queried'],
    ['SonarQube','See source Compose image','Static analysis','Local scan service and PowerShell launcher','sonar-project.properties; run-sonar-scan.ps1','Configured; not run'],
    ['PowerShell / POSIX shell','Host-dependent','Operations','Windows scan and container entrypoint scripts','run-sonar-scan.ps1; backend/docker-entrypoint.sh','Active scripts'],
    ['actionlint / Trivy','See locked tool installer','Quality/security tooling','Locked installation, workflow and secret/image checks','scripts/install_locked_tools.py; .github/workflows/','Configured; no new vulnerability audit'],
    ['JSON / YAML / TOML / Markdown','Format specifications','Data and configuration','Contracts, datasets, corpus, workflows, dependency declarations','backend/data/; manifests; docs/','Active'],
    ])
    text='''Versions below distinguish locally installed Python distributions from frontend lockfile versions and declared model identifiers. Installed does not mean every package is directly imported. Manifest ranges constrain compatibility; exact distribution versions describe this machine, not every deployment. Source paths establish integration; this report does not verify current external provider catalogs.

The primary tradeoff is a typed, service-based Python backend with a server-rendered React interface. SQLAlchemy keeps domain persistence explicit; LangGraph contributes resumable orchestration; local retrieval avoids using a hosted embedding API. Qdrant and Elasticsearch provide complementary retrieval signals but introduce two index lifecycles and failure dependencies. A cross-encoder can improve relevance ordering at additional inference cost; no measured gain is asserted here.

Frontend state uses React hooks and server components rather than an installed Redux/Zustand package. Forms use project components and validation logic rather than an identified form-framework dependency. No WebSocket subscription or browser real-time streaming implementation was established. Custom CSS provides styling; no Tailwind, shadcn, charting or browser upload-storage SDK is declared in the frontend manifest.

'''+table(['Technology','Version / evidence','Category','Actual purpose','Location','Status'],rows)
    # Preserve exact image declarations as source evidence rather than guessing runtime versions.
    for fn in ['docker-compose.yml','compose.stage4.yml','backend/Dockerfile','frontend/Dockerfile']:
        s=(ROOT/fn).read_text(encoding='utf-8')
        lines=[f'{i}: {l.strip()}' for i,l in enumerate(s.splitlines(),1) if re.search(r'^\s*(image:|FROM |ARG .*IMAGE)',l)]
        text+=f'\n## Image declarations: {fn}\n\n```text\n'+'\n'.join(lines)+'\n```\n'
    add('05_COMPLETE_TECHNOLOGY_STACK.md','Complete technology stack',text)

def architecture():
    add('06_SYSTEM_ARCHITECTURE.md','System architecture and design','''## High-level structure

The browser submits to Next.js same-origin proxy routes. Server components resolve a cookie-backed session and fetch FastAPI data without caching private responses. The backend receives a bearer token, resolves the active user and applies endpoint-level role dependencies. Services authorize the parent resource, validate transitions and references, call repositories or bounded AI components, and return domain objects serialized through public schemas or endpoint helpers.

The application is primarily synchronous at the service/database/model boundary. Async lifespan owns resources and ASGI handles request delivery; these facts do not make synchronous LLM/retrieval operations background jobs. No Celery/Redis worker or general task queue was identified. A long generation request remains a bounded request rather than a durable external job queue.

Startup verifies database identity/migration head before building RAG and graph runtimes. `ExitStack` registers cleanup so a later construction failure closes earlier resources. The graph runtime and knowledge application service are stored on application state and supplied through dependencies. PostgreSQL graph checkpoint transactions are separate from ORM business transactions: recovery logic is needed across that boundary.

## Object-oriented design

Services encapsulate use cases; repositories encapsulate persistence; Pydantic classes describe input/output contracts; SQLAlchemy classes map data. Protocols describe LLM, retrieval, storage, orchestration and action-handler seams. `GraphFactory` composes services and `ActionDispatcher` maps a closed action enum to handlers. `FileStorage` has a concrete local implementation; `LlmClient` has real, fake and unconfigured implementations. These are evidence of composition, abstraction and substitutable interfaces.

Inheritance is used by ORM models (`Base`), DTOs (`BaseModel`) and exception hierarchies. There is little reason to describe the application as an inheritance-heavy business hierarchy. Responsibility separation and constructor injection support selected SOLID intentions, but formal compliance with all five principles has not been proven. The graph mock, bounded provider adapter and repository abstractions demonstrate practical test seams rather than a general autonomous multi-agent platform.

## Communication and deployment

Browser-to-proxy communication is JSON or multipart. Proxy-to-FastAPI calls use the configured backend URL and bearer header. SQLAlchemy/psycopg access PostgreSQL; checkpointing uses its own pool. HTTP clients access Qdrant/Elasticsearch and an OpenAI-compatible `/chat/completions` endpoint. Knowledge ingestion is a separate CLI/operator path. The MCP runtime is in-process, with no verified externally exposed listener on the clinical request path.

Compose defines local infrastructure and a separate Stage 4 application stack. Dockerfiles and an entrypoint are implementation evidence, not proof a production deployment currently runs. The AWS/Cognito reference material under `docs/stage-0/` is a design proposal and selection record, not an implemented cloud identity integration. Diagrams in `diagrams/` distinguish present components from deployment concepts.

Evidence: `backend/app/main.py:46`, `backend/app/api/v1/router.py`, `backend/app/orchestration/graph.py`, `backend/app/orchestration/contracts.py`, `backend/app/workflow_actions/dispatcher.py`, `backend/app/services/file_storage.py`, and `frontend/lib/session.ts`.
''')
    front='''## Entry, routing and rendering

`frontend/app/layout.tsx` is the application layout. The App Router derives screens from the page files listed below; login and dashboard layouts lead to role-aware content. Server components fetch authorized data through helpers in `lib/api.ts`, `lib/backend.ts` and `lib/session.ts`. Stateful forms and workflow panels declare `use client`, maintain React state and call same-origin API routes.

## Authentication and session flow

The login proxy accepts email/password JSON and converts it to form-encoded `username`/`password` for the backend OAuth2 password login. On success it stores only the bearer token in an HttpOnly, SameSite=Lax cookie, with Secure enabled in production and a fixed 30-minute max age. Browser code does not receive the token. Server-side `getCurrentUser` asks `/api/v1/users/me` to validate it; it does not independently trust decoded token contents. Cookie lifetime can drift from a customized backend expiry because the login proxy uses a fixed value.

## Transport, forms and usability

The backend helper applies request-class deadlines: read 15 seconds, mutation/upload 240 seconds and download 120 seconds by default, each configurable within a validated bound. The underlying transport keeps its deadline through body reading. Error parsing expects a bounded envelope with `error_code`, `message`, `correlation_id` and optional `details`. Mutation hooks, idempotent submission helpers and upload helpers coordinate retries, pending states and error displays.

The dashboard links patient, encounter, appointment, document-review and intake workflows, with patient detail paths for medication, billing, counselling and files. Role-aware controls improve usability; backend authorization remains authoritative. A UI button's presence does not prove access for all roles. The frontend tests cover workflow/review/transport interactions but are not a full real-browser usability or accessibility certification.

Custom CSS and responsive layout rules are present. Labels, error text and dialogs need per-screen keyboard, focus, contrast and screen-reader review before claiming accessibility compliance. There is no verified push subscription; workflow refresh is request-driven. No browser voice-capture or VLM screen was identified.

## Page and route hierarchy

'''
    rows=[]
    for x in INV['frontend']:
        if x['path'].endswith('page.tsx'):
            route=x['path'].removeprefix('frontend/app').removesuffix('/page.tsx') or '/'
            rows.append([route,x['path'],'Client' if x['client'] else 'Server/default',', '.join(x['imports'])])
    front+=table(['Screen route','Source','Rendering','Direct dependencies'],rows)
    front+='\n## Component and frontend helper inventory\n\n'
    rows=[[x['path'], 'Client' if x['client'] else 'Server/shared',', '.join(x['exports']) or 'Module/style',', '.join(x['api_paths']) or 'See imports / backend helpers'] for x in INV['frontend'] if '/components/' in x['path'] or '/lib/' in x['path']]
    front+=table(['File','Boundary','Exports','Literal API paths'],rows)
    front+='\n## Browser-facing proxy endpoints\n\nProxy paths preserve the session boundary; they do not represent extra independent clinical business rules. Not every backend route has a matching browser proxy: some backend capabilities are used by server-side fetches or remain API-only.\n\n'
    rows=[]
    for x in INV['frontend']:
        if x['path'].endswith('/route.ts'):
            rows.append([x['path'].removeprefix('frontend/app').removesuffix('/route.ts'),', '.join(x['exports']),', '.join(x['imports']),x['path']])
    front+=table(['Proxy path','Methods/exports','Dependencies','Source'],rows)
    add('07_FRONTEND_ARCHITECTURE.md','Frontend architecture and user experience',front)
    text='''## Layer responsibilities

`api/v1/endpoints` owns HTTP extraction and serialization. `dependencies` supplies active users, role checks, request-scoped sessions, services, graph resources and idempotency keys. `services` owns domain operations. `repositories` owns scoped queries and persistence mechanics. `models` defines relational data; `schemas` defines public contracts; `core` owns settings, payload bounds, traffic controls, errors, logging and observability.

Mutating services normally do not commit. The HTTP idempotency wrapper or owning orchestration path controls commit/rollback so business rows and audit events can be one transaction. `get_db` yields a session and closes it in `finally`; closing alone is not an implicit successful commit. Consult individual mutators for exceptional boundaries. SQLAlchemy's engine uses pre-ping with pool size 5 and max overflow 10. Graph resources use a separate process-scoped checkpoint pool.

## Request pipeline

1. Correlation middleware assigns/propagates the request identifier and observability context.
2. Payload/traffic middleware bounds accepted work; CORS permits configured origins.
3. FastAPI validates UUID/query/body DTOs and resolves authentication dependencies.
4. Endpoint calls the owning service; service performs current resource authorization before lookup-dependent disclosure or mutation.
5. Repositories query/update SQLAlchemy objects; audit and idempotency capture the operation within the appropriate transaction.
6. Public schemas or explicit serializers produce the response; exception handlers normalize domain errors.

Health, readiness and metrics routes are separate. Liveness reports basic application information; readiness checks database/usage-control availability when wired; metrics are explicitly single-process counters and duration totals. None is a cluster-wide tracing or alerting system. Readiness is not a complete LLM-and-RAG semantic-quality check.

## Backend package register

'''
    groups={}
    for p,x in PY.items():
        if p.startswith('backend/app/'):
            group=p.split('/')[2]
            groups.setdefault(group,[]).append(x)
    text+=table(['Package','Files','Responsibility'],[[g,len(xs), {'api':'HTTP endpoints, helpers and router composition','core':'Settings, middleware, bounds, traffic, errors and logs','db':'Engine, sessions, migration and safety checks','dependencies':'FastAPI injection and authorization','evaluation':'Offline/live evaluation, durable reporting and regression gates','llm':'Provider adapter, prompts, parsing, schemas and grounding','mcp':'Read-only capability-scoped tool runtime','models':'ORM entities and domain enums','orchestration':'Graph state, services, runtime and review nodes','rag':'Ingestion, embeddings, hybrid retrieval and search adapters','repositories':'Relational query and persistence layer','schemas':'Validation and public DTO contracts','security':'Password hashing and token handling','services':'Application use cases','workflow_actions':'Explicit action approval, identity and dispatch'}.get(g,'Application entry/support module')] for g,xs in sorted(groups.items())])
    text+='\n## Security and failure boundaries\n\nMissing credentials select `UnconfiguredLlmClient` outside tests and fail explicitly; tests select `FakeLlmClient`. The real HTTP client maps transport/timeouts/status/refusal/truncation into typed errors. Domain failures should not be mistaken for transport failure: explicit workflow actions can return HTTP 200 with an execution status of `failed`. The complete route inventory captures declared responses; custom exception behavior is listed in the security section.\n'
    add('08_BACKEND_ARCHITECTURE.md','Backend architecture',text)

def ai():
    text='''## Model and provider integration

`LlmClient` is a protocol exposing `complete(LlmRequest) -> LlmResult`. `OpenAICompatibleLlmClient` posts a model name and system/user messages to `{base_url}/chat/completions` using HTTPX. The default settings contain a Gemini-compatible endpoint and the model string `gemini-3.8-flash`. These are source defaults, not a verified public model catalog or evidence that the configured account can call it. The adapter includes conditional Groq structured-output support and OpenCode session headers. The active private `.env` was intentionally not read, so the user's selected live provider is unknown in this report.

Test mode always chooses `FakeLlmClient`; a missing live API key produces `UnconfiguredLlmClient`, which raises a typed configuration error. There is no silent switch to fabricated clinical output. Default live timeout is 30 seconds, temperature 0.0, and at most three configured attempts. `complete_structured` clamps attempts to 1-3, parses JSON, validates a Pydantic output model, records wall-clock latency/retry metadata, and raises on exhausted failure. Fatal errors and missing configuration are not retried. Provider cooldown hints are bounded; a long cooldown is returned rather than sleeping without limit. There is no general exponential sleep for every retryable error: the inspected sleep branch specifically handles provider-unavailable hints.

The real adapter bounds prompt bytes and output tokens when usage controls are active. It classifies timeout/HTTP/status failures, refusal responses and non-stop finish reasons. Usage fields are recorded when supplied by the provider; their presence does not implement verified monetary billing or cost-per-request accounting. Prompt versions, workflow/case IDs and model metadata support traceability. Context is explicitly assembled evidence, not an unbounded chat-history memory.

## Knowledge ingestion and hybrid retrieval

The parser accepts controlled `.md` and `.txt` source files inside a resolved corpus root. Required frontmatter includes document ID, title, source, type, version, effective date, category and department. It rejects missing metadata, empty documents, duplicate IDs and paths outside the root. It does not fetch arbitrary remote URLs or ingest patient attachment blobs.

Chunking respects ATX headings, paragraphs and numbered procedure groups. Character budgets are target 1,800, minimum 400, maximum 3,200, overlap 300; comments approximate these as 450/100/800/75 tokens using four characters per token. These are character budgets, not tokenizer-enforced lengths. IDs are deterministic from source identity/version/chunk position and source references retain version and chunk index.

`SentenceTransformer` creates dense vectors using configured `BAAI/bge-small-en-v1.5`, dimension 384. Qdrant stores vector/payload data. Elasticsearch stores the corresponding lexical documents. Ingestion maintains both indexes and verifies identities/credentials through infrastructure adapters; partial replacement and consistency deserve integration/recovery tests. Source presence does not prove the current running indexes are healthy or synchronized.

The retriever normalizes the query, validates top-K and per-backend candidate limits, applies common filters, queries the selected semantic/lexical branches, fuses results and optionally reranks hybrid candidates. Defaults are top-K 5, candidate-K 20, RRF k=60 and rerank cap 20. Code maxima are 20 final results and 50 candidates per branch. A direct call without candidate-K can derive a different default; report settings and call-site defaults separately.

Reciprocal Rank Fusion adds 1/(k+rank) for each occurrence of a chunk in the ranked branch lists. It combines rank positions rather than incomparable raw vector and lexical scores. The optional `cross-encoder/ms-marco-MiniLM-L-6-v2` scores query/passage pairs and changes final ordering. Metadata records candidate counts, strategy, reranking, evidence flag, model identifiers and retrieval latency. Hybrid mode requires both backends; failure of one is surfaced instead of silently treating one-branch output as hybrid. Empty results explicitly set `evidence_found=False`. A nonempty result set alone does not establish clinical relevance or validated no-match calibration.

## Agent and graph lifecycle

The graph is START -> intake -> records retrieval -> knowledge retrieval -> documentation -> human review -> mock action -> END, with invalid intake and rejected review ending early. Records retrieval queries authorized relational context; the knowledge agent uses the LLM to formulate a structured query, then calls the retrieval application service. It does not directly hold database/search clients. The documentation agent builds bounded data blocks, sends the advertised output JSON schema and passes the result to deterministic grounding. The standard draft request explicitly asks for a SOAP note.

`human_review_node` invokes a genuine LangGraph interrupt. Pre-interrupt nodes avoid business-table side effects; checkpoint state is the durable intermediate result. Orchestration services authorize start/read/resume and persist an accepted draft through controlled business logic. Approval does not automatically finalize the ordinary clinical document. Regeneration uses a previous draft and reviewer feedback, increments a bounded attempt count (default two), retains revisions and revalidates grounding. Feedback is an instruction input, not a new authoritative patient fact.

## Grounding, proposal safety and isolation

Prompt wrappers label source content as data and separate reviewer instructions. Local checks validate citations against allowed chunks and compare patient assertions with authorized evidence, including lexical/field/negation/time considerations implemented in the grounding modules. Output schemas constrain shape, while grounding and proposal validation add semantic checks. These controls reduce defined failure classes; they do not prove universal hallucination prevention or prompt-injection immunity.

Pre-visit summaries render at most 200 evidence items and 40,000 evidence characters. Proposal evidence rendering is capped at 20,000 characters. Normalizers retain provenance, conflicts, gaps and history bounds. Generation components have no database handle or action capability. A clinical proposal decision updates its own projection and immutable decision history, not the patient's treatment record. This is a review aid, not autonomous prescribing.

MCP exposes a closed set of six read tools: patient lookup, encounter lookup/search, clinical-document lookup, patient appointments, and encounter records. Capability profiles restrict visibility and dispatch; schemas bound results and SQL statement timeout. Mutations and arbitrary SQL names are forbidden at registry construction. The main generation agents remain on their prompt/service path; the existence of MCP does not show that LLM tool calling controls the clinical graph.

## Absent capabilities and evaluation boundaries

No implemented vision-language model, image inference, OCR pipeline, speech recognition, text-to-speech, audio streaming, training pipeline, custom deep-learning architecture or fine-tuning loop was identified in the inspected application. Attachment MIME acceptance is not vision support. PyTorch/Transformers arrive through local retrieval inference dependencies rather than proving custom ML training.

Evaluation modules implement retrieval precision/recall, reciprocal rank, nDCG, grounding/citation/documentation checks, injection checks, safety hard gates, regression comparisons, provenance compatibility, repeatability summaries, latency/reliability observations and durable case-level artifacts. Live LLM/index runs are opt-in. The fresh tests here validate these mechanics and fixtures; they do not supply new live-model accuracy, clinical quality, cost, or retrieval benchmark scores. See section 16 for metric interpretation.

## Implementation-grounded pseudocode

```text
authorize actor and encounter
validate referenced intake belongs to encounter
records = retrieve scoped relational context
query = validate_schema(LLM(query_prompt(records)))
semantic = Qdrant.search(embed(query), filters, candidate_k)
lexical = Elasticsearch.search(query, filters, candidate_k)
ranked = RRF(semantic, lexical, k=60)
if hybrid and reranker configured: ranked = rerank(query, ranked[:cap])
knowledge = ranked[:top_k] with versioned source IDs
candidate = validate_schema(LLM(draft_prompt(records, knowledge)))
draft = deterministic_grounding(candidate, records, allowed_chunks)
checkpoint draft and interrupt for human decision
if approved: persist accepted draft using orchestration service
if explicit action request later: reauthorize and execute local handler
```

This pseudocode summarizes the default hybrid path; it is not a claim all calls use the same strategy or that indexes/LLM were contacted during this report.
'''
    text+='\n## AI source register\n\n'+table(['Source','Role'],[[ref(p),x['doc'].split('\n')[0]] for p,x in PY.items() if p.startswith(('backend/app/llm/','backend/app/rag/','backend/app/orchestration/')) and x['symbols']])
    add('09_AI_ML_LLM_RAG_ARCHITECTURE.md','AI, LLM, RAG and orchestration',text)

def database():
    text='''## Stores and ownership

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

'''
    for t in DB:
        text+=f"\n### Table: {t['name']}\n\n"
        source=[]
        for p,x in PY.items():
            if p.startswith('backend/app/models/'):
                for s in x['symbols']:
                    if any(a['name']=='__tablename__' and a['value'].strip("'\"")==t['name'] for a in s.get('assigns',[])):
                        source.append(ref(p,s['name']))
        text+='Source: '+', '.join(source)+'.\n\n'
        text+=table(['Column','SQL type','Nullable','Key / index','Reference'],[[c['name'],c['type'],c['nullable'],', '.join(k for k,v in [('PK',c['primary_key']),('unique',c['unique']),('index',c['index'])] if v) or '-',', '.join(c['foreign_keys']) or '-'] for c in t['columns']])
        text+='\nConstraints: '+ '; '.join(c['type']+' '+c['name']+(' ['+c['sql']+']' if c['sql'] else '') for c in t['constraints'])+'.\n'
        if t['indexes']:text+='Indexes: '+'; '.join(i['name']+' ('+', '.join(i['columns'])+')'+(' UNIQUE' if i['unique'] else '') for i in t['indexes'])+'.\n'
    text+='\n## Alembic revision register\n\n'
    rows=[]
    for p,x in PY.items():
        if '/alembic/versions/' in p:
            s=(ROOT/p).read_text(encoding='utf-8')
            names=re.findall(r'(?:revision|down_revision)\s*(?::[^=\n]+)?=\s*([^\n]+)',s)
            rows.append([p,' -> '.join(names),x['doc'].split('\n')[0]])
    text+=table(['Migration','Revision declarations','Purpose'],rows)
    add('10_DATABASE_DESIGN.md','Database design and data management',text)

def schema_short(s):
    if '$ref' in s:return s['$ref'].split('/')[-1]
    if 'anyOf' in s:return ' OR '.join(schema_short(x) for x in s['anyOf'])
    if 'allOf' in s:return ' AND '.join(schema_short(x) for x in s['allOf'])
    if s.get('type')=='array':return 'array<'+schema_short(s.get('items',{}))+'>'
    if 'enum' in s:return 'enum '+', '.join(map(str,s['enum']))
    return s.get('type','object')+(' ('+s['format']+')' if 'format' in s else '')

def apis():
    routes={(r['method'].lower(),r['path']):(x,r) for x in PY.values() for r in x['routes']}
    text='''## Contract authority and common behavior

The inventory is reconciled from 89 endpoint decorators and 89 generated OpenAPI operations. The extracted OpenAPI was generated by importing the app factory with an isolated test environment, without running lifespan, connecting to storage or dispatching a provider request. The extraction validates registration/schema generation, not live endpoint behavior. Full machine-readable contracts are in `evidence/openapi.json`.

Authenticated operations use bearer authentication. The exact dependency signature below identifies `require_admin`, `require_doctor`, `require_any_role`, or other auth dependencies. Role admission is only the first check: the service enforces care relationship/encounter ownership and business state. A route admitting both roles may still deny an administrator a clinical mutation. Health/ready/metrics are public in the inspected router; authorization of knowledge-health and each business operation follows the listed dependency contract.

Many mutators accept an optional `Idempotency-Key`. The wrapper fingerprints canonical request data, binds results to the caller/endpoint, reauthorizes before replay, and uses a unique database record to avoid duplicates. A reused key with a different request conflicts. Action-level logical idempotency is an additional domain mechanism, not merely the HTTP header cache.

OpenAPI commonly declares success and 422 validation responses while custom exception handlers generate additional runtime errors. Depending on operation these include 401 missing/invalid/inactive authentication, 403 role denial, privacy-preserving 404 resource denial, 409 state/version/overlap/idempotency conflicts, 413 payload limits, 429 admission limits, and typed service/provider/storage failures. The error-class register in section 14 lists actual declared mappings. These statuses are not guaranteed for every endpoint. API action execution can intentionally return HTTP 200 with `status: failed`; clients must inspect the execution body.

The following entries include parameters, request-body schema, declared response contracts, route source, dependencies and called application operations. Referenced schemas are fully listed after the endpoint inventory, including defaults and validation constraints. Some endpoint functions deliberately serialize dictionaries instead of declaring `response_model`; an untyped OpenAPI object is documented as such rather than inventing a response shape.

'''
    for path,ops in API['paths'].items():
        for method,o in ops.items():
            if method not in {'get','post','put','patch','delete','head'}:continue
            x,r=routes.get((method,path),({},{}))
            text+=f'\n### {method.upper()} {path}\n\n'
            text+='Purpose: '+o.get('summary',r.get('function','Operation'))+'.\n\n'
            desc=o.get('description') or r.get('doc')
            if desc:text+=desc+'\n\n'
            text+='Implementation: '+ref(x['path'],r['function'])+'.\n\n'
            text+='Dependency and input signature:\n\n```text\n'+textwrap.fill(r.get('signature',''),100,break_long_words=False,break_on_hyphens=False)+'\n```\n\n'
            params=o.get('parameters',[])
            if params:text+=table(['Parameter','Location','Required','Type / validation'],[[p['name'],p['in'],p.get('required',False),schema_short(p.get('schema',{}))+' '+json.dumps({k:v for k,v in p.get('schema',{}).items() if k not in {'type','title','$ref','anyOf'}},ensure_ascii=True)] for p in params])
            else:text+='Parameters: no explicit path/query/header parameters in OpenAPI beyond security/dependency behavior.\n'
            req=o.get('requestBody',{})
            text+='\nRequest body: '+('; '.join(ct+' -> '+schema_short(v.get('schema',{})) for ct,v in req.get('content',{}).items()) or 'none declared')+('. Required.' if req.get('required') else '.')+'\n\n'
            resp=[]
            for code,v in o.get('responses',{}).items():
                resp.append([code,v.get('description',''),'; '.join(ct+' -> '+schema_short(c.get('schema',{})) for ct,c in v.get('content',{}).items()) or 'No body declared'])
            text+=table(['Declared status','Description','Response schema'],resp)
            calls=[c for c in r.get('calls',[]) if not c.startswith(('str','dict','list','set','tuple','status.','Page','Depends'))]
            text+='\nApplication/serialization calls: '+', '.join('`'+c+'`' for c in calls)+'.\n'
            matches=[f['path'] for f in INV['frontend'] if any('/api/v1'+a.removeprefix('/api')==path for a in f['api_paths'])]
            text+='Frontend use: '+(', '.join('`'+m+'`' for m in matches) if matches else 'See corresponding screen/proxy inventory and `frontend/lib/api.ts`; dynamic paths are not fully resolved by literal matching.')+'\n'
    text+='\n## Complete request and response schema dictionary\n\nRequired means required by the generated schema. Defaults are schema defaults; they do not expose private runtime configuration. Inline JSON constraints are retained to avoid losing length, range, pattern and enum rules.\n'
    for name,s in API.get('components',{}).get('schemas',{}).items():
        text+=f'\n### Schema: {name}\n\n'
        if s.get('description'):text+=s['description']+'\n\n'
        if 'properties' in s:
            rows=[]
            for n,p in s['properties'].items():
                constraints={k:v for k,v in p.items() if k not in {'title','description','type','$ref','anyOf','allOf','items'}}
                rows.append([n,'Yes' if n in s.get('required',[]) else 'No',schema_short(p),json.dumps(constraints,ensure_ascii=True),p.get('description','')])
            text+=table(['Field','Required','Type / reference','Constraints / default','Meaning'],rows)
        else:text+='```json\n'+json.dumps(s,indent=2,ensure_ascii=True)+'\n```\n'
    text+='''
## Synthetic request/response examples

These examples illustrate shapes and are not captured responses. IDs, names and credentials below are synthetic. Request validation still depends on the full schema above.

```http
GET /api/v1/patients/11111111-1111-4111-8111-111111111111
Authorization: Bearer <synthetic-access-token>
```

A successful patient response uses `PatientPublic` (fields defined above). An unauthorized or missing resource can use the same not-found error to avoid identity disclosure.

```json
{"error_code":"validation_error","message":"Request validation failed.",
 "correlation_id":"synthetic-report-example"}
```

```http
POST /api/v1/auth/login
Content-Type: application/x-www-form-urlencoded

username=doctor%40example.invalid&password=<synthetic-password>
```

```json
{"access_token":"<synthetic-jwt>","token_type":"bearer"}
```

Login success is a backend contract; the Next.js login proxy returns `{"ok": true}` and sets the HttpOnly cookie instead of returning that token to browser code.

## Coverage notes

No duplicated method/path was found in the extracted operation inventory. The frontend has fewer proxy files than backend operations; this is not automatically a defect because server-side queries use backend helpers. API-only users/me, user-directory, knowledge, tasks and communication-draft capabilities must be assessed by their actual consumers. Live response bodies and full authorization matrices were not recaptured through a running server for this report.
'''
    add('11_COMPLETE_API_DOCUMENTATION.md','Complete API documentation',text)

MODULES=[
('Identity and sessions','auth_service.py','AuthService','Login/register and active-account validation','Email/password or bearer token','Password hash verification -> JWT issue/validation -> current database user','Token or public user','UserRepository; security/jwt.py; security/password.py','Invalid credentials and inactive/invalid-token errors; no verified SSO/MFA'),
('Patient records and matching','patient_service.py','PatientService','Create/update scoped patient demographics','Patient DTOs, search, UUID','Role admission -> normalized identifiers -> service/reference validation -> repository/audit','PatientPublic or paginated records','PatientRepository; patient_matching_service.py; patient_access.py','Possible/ambiguous identity matches need explicit resolution; no probabilistic clinical identity guarantee'),
('Encounters','encounter_service.py','EncounterService','Manage assigned patient visits','Patient/doctor references, reason, status','Authorize -> validate cross-entity references -> enforce transition -> persist/audit','Encounter and scoped workflow link','EncounterRepository; ReferenceValidator','Completed/cancelled terminal states; stale or unauthorized context is denied'),
('Manual intake','intake_service.py','IntakeService','Store structured encounter intake and completeness','Encounter UUID, structured intake fields','Scope encounter -> compute missing mandatory fields -> persist validation status','Intake record with complete/incomplete state','IntakeRecordRepository','Does not diagnose; incomplete input must not become fabricated evidence'),
('Progressive patient intake','patient_intake_service.py','PatientIntakeService','Resumable identity/demographic/symptom interview','Session UUID, expected version, answers and explicit choices','Identify -> demographics -> symptoms -> bounded question selection/interpretation -> completeness -> complete/transfer','Persisted session state and encounter intake','PatientIntakeSessionRepository; intake_questioning.py; patient_history_service.py','Optimistic version guards and allowed operations; typed text is not voice capture'),
('Clinical document lifecycle','clinical_document_service.py','ClinicalDocumentService','Author/edit/submit/reject/finalize clinical records','Document DTOs, expected version, decision reason','Scope encounter -> state/version checks -> update document -> audit','ClinicalDocumentPublic','ClinicalDocumentRepository','Drafted -> pending_review -> finalized/rejected; rejected can reopen; finalized is terminal'),
('Appointments','appointment_service.py','AppointmentService','Create/list and transition local appointments','Patient, doctor, start/end, optional encounter','Authorize -> reference/time validation -> overlap check -> DB exclusion constraint -> audit','AppointmentPublic','AppointmentRepository','No external calendar delivery; timezone/overlap/transaction failures remain typed'),
('Records retrieval','records_retrieval_service.py','RealRecordsRetrievalService','Assemble authorized structured context for workflow','Workflow state, patient/encounter/intake identifiers','Validate linked identities -> bounded relational reads -> construct source metadata','Patient/intake/encounter/document/appointment context','SQLAlchemy repositories and graph session','Read-only business access; privacy must precede retrieval; opaque files are not extracted facts'),
('Knowledge retrieval','knowledge_retrieval_service.py','KnowledgeRetrievalApplicationService','Retrieve controlled knowledge passages','Normalized query, filters, top-K and strategy','Application limits -> hybrid retriever -> metadata-rich passages','RetrievalResult with evidence flag','RagRuntime; Qdrant/Elasticsearch; local models','Both hybrid backends required; relevance of nonempty hits still needs evaluation'),
('AI drafting and revision','documentation_agent.py','DocumentationAgent','Transform authorized context to grounded draft','Records, knowledge, prior draft and reviewer instructions','Build versioned prompt/schema -> LLM -> parse/validate -> ground -> attach metadata','DocumentationResult; no direct DB write','complete_structured; llm/grounding.py','Bounded attempts; feedback is not clinical evidence; generation-only authority'),
('Durable workflow and review','workflow_orchestration_service.py','WorkflowOrchestrationService','Start/read/resume/regenerate a clinical workflow','Encounter/intake identity, review decision and versioned context','Authorize -> lock/checkpoint -> run graph -> interrupt -> save accepted revision/document -> resume/reconcile','Workflow public projection and revisions','GraphRuntime; DocumentRevisionService; clinical document service','Checkpoint/ORM transactions are separate; graph action node remains mock'),
('Explicit workflow actions','workflow_action_service.py','WorkflowActionService','Create deliberate local follow-up artifacts after approval','Workflow UUID, action type and typed parameters','Approval/ownership gate -> canonical logical key -> advisory lock -> existing result/retry -> handler -> audit','Execution record linked to local resource','ActionDispatcher; appointments; tasks; communication drafts','No external messaging; successful action not repeated; failed execution can be HTTP 200 body'),
('Pre-visit summaries','pre_visit_summary_service.py','PreVisitSummaryService','Summarize bounded history and disclose conflicts/gaps','Authorized patient/session history and summary request','Care relationship -> history normalization -> conflicts/gaps -> bounded model -> claim validation -> save','PreVisitSummaryPublic','PatientHistoryService; PreVisitSummaryGenerator','History truncation is explicit; unverified facts cannot become established history'),
('Clinical proposals','clinical_proposal_service.py','ClinicalProposalService','Generate grounded review-only proposals','Patient/session evidence and proposal type','Authorize -> bounded evidence -> LLM batch -> safety/grounding -> persist proposals','Proposal list/status','ClinicalProposalGenerator; ProposalSafetyValidator; ProposalGrounder','Not diagnosis/prescribing; supported proposal kinds constrained by schema'),
('Proposal decisions','clinical_proposal_decision_service.py','ClinicalProposalDecisionService','Record clinician accept/reject/modify decisions','Proposal UUID, expected version, decision/reason/modification','Lookup -> ownership -> safety/transition/version validation -> append decision -> update projection/audit','ProposalDecisionResponse','ClinicalProposalRepository; ProposalDecisionRepository','Only proposal lifecycle changes; immutable decision history; no patient treatment mutation'),
('Medication history','medication_record_service.py','MedicationService','Record attributed medication history','Medication DTO, patient/optional encounter, dates/status','Scope patient -> reference/date validation -> persist and audit','MedicationRecordPublic','MedicationRecordRepository','Records human-stated history; no automatic prescribing or dosage calculation'),
('File attachments','patient_file_service.py','PatientFileService','Upload/list/download/delete opaque files','Multipart bytes, declared MIME, filename, patient/encounter','Authorize -> validate metadata/bounds -> store/hash -> metadata/audit -> scoped read/delete','File metadata or streamed content','PatientFileRepository; LocalFileStorage','25 MiB default; no parsing/AV/OCR established; cross-store delete/commit recovery needs verification'),
('Billing','billing_service.py','BillingService','Invoices, lines, issuance/void and append-only payments','Integer minor-unit line/payment DTOs, currency','Authorize -> validate lines/currency -> server totals -> row lock -> balance guard -> append/audit','Invoice lines/payments and derived balances','InvoiceRepository; PaymentRepository','No gateway; integer units avoid float drift; issued financial history cannot be rewritten arbitrarily'),
('Counselling history','counselling_session_service.py','CounsellingSessionService','Record education/counselling and follow-up observations','Patient/session DTO, topics, understanding and follow-up','Scope patient -> validate related references/follow-up -> persist/audit','CounsellingSessionPublic','CounsellingSessionRepository','Understanding is a recorded observation, not inferred patient comprehension'),
('Audit and idempotency','idempotency_service.py','IdempotencyService','Correlate durable mutations and suppress duplicate requests','Actor, endpoint, request fingerprint, idempotency key','Reauthorize -> canonical hash -> existing result/unique insertion -> operation transaction -> store response','Original/replayed response and audit trail','IdempotencyKeyRepository; AuditService','Not a distributed universal exactly-once platform; key/payload mismatch conflicts'),
]

def modules():
    text='''Each module below distinguishes source implementation from fresh execution. The passing offline selection provides evidence for isolated logic, not blanket proof of every connected path. Major classes/methods are extracted from source and referenced with line numbers. Database operations and API contracts should be read together with sections 10 and 11.

'''
    for name,file,cls,purpose,inp,logic,output,deps,limits in MODULES:
        p='backend/app/services/'+file;x=PY[p]
        sy=next((s for s in x['symbols'] if s['name']==cls),{})
        text+=f'\n## {name}\n\n'
        text+=f'**Purpose / problem solved:** {purpose}.\n\n**Input:** {inp}.\n\n**Chronological processing:** {logic}.\n\n**Output:** {output}.\n\n**Dependencies and database interactions:** {deps}.\n\n**Source:** {ref(p,cls)}.\n\n**Implementation status:** Verified from source; isolated tests passed as a selection, connected runtime not rerun.\n\n**Error, security and limitations:** {limits}.\n\n'
        text+='**Technology / frontend / API interaction:** Python service layer with Pydantic/SQLAlchemy where persistence is used; the owning routes in section 11 and screen/proxy entries in section 7 define actual consumers. LLM/RAG dependencies apply only where named above.\n\n'
        if sy.get('doc'):text+='**Implementation contract (source docstring):** '+sy['doc'].replace('\n',' ')+'\n\n'
        methods=[m for m in sy.get('methods',[]) if not m['name'].startswith('_')]
        if methods:
            text+=table(['Method','Source line','Responsibility / direct calls'],[[m['name'],m['line'],m['doc'].split('\n')[0] or ', '.join(c for c in m['calls'] if c.startswith(('self.','session.')))[:700]] for m in methods])
        text+='\n**Possible enhancement (proposed):** Expand boundary-specific negative-path and recovery evidence for this module, measure the actual user journey, and keep public documentation synchronized with the owning contract. Module-specific priorities are listed in sections 19-20.\n'
    text+='\n## Additional service, infrastructure and utility register\n\nThe following register covers helper modules, protocol adapters, evaluators, repositories and operational scripts. A source docstring is a design assertion, not independent behavioral proof; methods and tests provide the traceable implementation points.\n\n'
    major={'backend/app/services/'+m[1] for m in MODULES}
    for p,x in PY.items():
        if p in major or not x['symbols'] or p.startswith(('backend/tests/','backend/phase12_e2e/','backend/workflow_recovery_tests/','backend/alembic/','backend/app/models/','backend/app/schemas/','backend/app/api/v1/endpoints/')):continue
        if not p.startswith(('backend/app/','scripts/','backend/run_offline','backend/ci_offline')):continue
        text+=f"\n### {p}\n\n{x['doc'].split(chr(10))[0] or 'Supporting implementation module.'}\n\n"
        text+=table(['Symbol','Line','Contract / methods'],[[s['name'],s['line'],(s['doc'].split('\n')[0] if s['doc'] else '')+(' Methods: '+', '.join(m['name'] for m in s.get('methods',[])) if s.get('methods') else '')] for s in x['symbols']])
    add('12_MODULE_BY_MODULE_ANALYSIS.md','Module-by-module implementation analysis',text)

WORKFLOWS=[
('Login and session','Login page','Browser -> Next login proxy -> backend auth service -> users table -> signed token -> HttpOnly cookie -> users/me on subsequent server requests','Wrong password, inactive account and malformed/expired token are denied; frontend transport errors remain distinct.','auth/login','auth_service.py'),
('Patient and encounter registration','Patients/new and encounters/new','Admin submits patient -> service validates/persists/audits -> admin creates encounter with patient and assigned doctor -> scoped detail page loads','Invalid parent references, denied role and idempotency mismatch are rejected.','patients','patient_service.py'),
('Progressive intake and transfer','Dashboard intake','Resolve identity -> start session -> capture demographics and symptoms -> ask/answer/decline bounded questions -> retrieve history -> complete -> explicit transfer into encounter intake','Ambiguous identity, stale version, invalid transition, unsafe/unsupported interpreted facts and incomplete required data stop progression.','patient-intake','patient_intake_service.py'),
('Grounded AI draft and human review','Encounter workflow panel','Start workflow -> authorize encounter/intake -> checkpoint intake/records -> LLM query -> hybrid knowledge -> LLM draft -> local grounding -> checkpoint review interrupt -> doctor inspect/edit/approve/reject','Provider or search failure surfaces typed failure; rejected review terminates; approval saves an accepted draft but is not document finalization.','workflows','workflow_orchestration_service.py'),
('Bounded regeneration','Human-review panel','Doctor submits feedback -> service checks remaining attempts and revision identity -> build revision prompt with prior draft and authorized evidence -> schema validation/grounding -> save revision -> return to review','Feedback cannot create patient evidence; default two regenerations; concurrent/stale review attempts fail.','workflows','document_revision_service.py'),
('Manual document finalization','Document detail/review queue','Author draft -> optional content edit -> submit -> assigned doctor finalizes or rejects -> if rejected reopen to draft -> audit each transition','Finalized is terminal; rejection reason and expected-version rules apply; clinical finalization is separate from graph acceptance.','clinical-documents','clinical_document_service.py'),
('Explicit follow-up action','Approved workflow action panel','Doctor submits typed action parameters -> gate checks checkpoint approval and persisted document -> canonical logical key/advisory lock -> reuse or dispatch handler -> create local appointment/task/draft -> commit execution plus audit','Overlap may create failed execution response; HTTP 200 does not imply action success; no external delivery.','workflows','workflow_action_service.py'),
('Pre-visit summary and proposal review','Intake/patient context panels','Read bounded history -> normalize facts/conflicts/gaps -> generate validated summary/proposal -> verify provenance/safety -> persist -> doctor records versioned proposal decision','Missing evidence stays disclosed; a decision changes proposal records only.','pre-visit-summaries','pre_visit_summary_service.py'),
('File upload and download','Patient files page','Authorize patient -> receive multipart stream -> enforce byte limit/type metadata -> write temporary blob/hash -> atomic final object -> relational metadata/audit -> scoped download','Oversize, path traversal and storage failure are handled; content is not parsed; DB/blob failure is a separate recovery boundary.','patients','patient_file_service.py'),
('Invoice and payment','Patient billing pages','Create draft lines -> compute integer totals -> issue -> row-lock invoice for payment -> check remaining balance -> append payment -> update cached paid amount and audit','Overpayment, invalid currency/amount/state and stale operations fail; no payment gateway is contacted.','invoices','billing_service.py'),
('Medication/counselling recording','Patient history extension pages','Scope patient -> validate optional encounter/date/follow-up links -> preserve author-stated observations -> insert/update allowed record -> audit -> render history','No diagnosis, prescription or inferred comprehension is produced.','medication-records','medication_record_service.py'),
]

def workflows():
    text='''These workflows reconstruct source execution paths; they are not fresh browser recordings. Each sequence source under `diagrams/sequence_*.mmd` maps the user objective to frontend, API, service and persistence steps. LLM/external calls are present only in the relevant generation/retrieval workflow; operational CRUD does not automatically invoke AI.

'''
    for i,(name,entry,steps,errors,route,file) in enumerate(WORKFLOWS,1):
        text+=f'\n## {i}. {name}\n\n**Objective / entry:** {entry}.\n\n**Execution:** {steps}.\n\n**API family:** `/api/v1/{route}` (exact operations in section 11).\n\n**Service evidence:** {ref("backend/app/services/"+file)}.\n\n**Error and fallback scenarios:** {errors}\n\n**User-visible result:** The relevant public record, state or typed error is rendered by the screen/proxy pair in section 7. Successful generation remains visibly reviewable draft/proposal data; successful local CRUD is not an external-service confirmation.\n\n**Sequence diagram:** `diagrams/sequence_{i:02d}.mmd`.\n'
    add('13_END_TO_END_WORKFLOWS.md','End-to-end system workflows',text)

def security_testing():
    text='''## Implemented application controls

Passwords are hashed with bcrypt; the API issues expiring signed JWTs using a configured HMAC algorithm. Authentication resolves the user from PostgreSQL and denies inactive users, so role and activation are not trusted solely from stale token contents. Reusable role dependencies admit doctor/admin combinations; services then enforce actual patient care relationships or encounter assignment. A doctor may read shared patient context through an assigned encounter or a non-cancelled appointment; some encounter-specific operations use the stricter assigned-doctor boundary.

Patient-scoped helpers deliberately return the same not-found class for invisible and missing resources. Cross-entity reference validation rejects mismatched patient/encounter anchors. Version guards reject stale clinical documents, intake state and proposal decisions. Appointment exclusion constraints and invoice row locks protect races beyond sequential validation. Explicit actions use approval checks, current ownership, canonical parameters, a logical uniqueness constraint and a PostgreSQL advisory transaction lock.

Next.js retains tokens in HttpOnly SameSite cookies, enables Secure in production, and uses server-only session resolution. CORS uses configured origins. Payload middleware and DTO field limits bound requests; usage controls include per-user/global budgets, concurrency leases, input bytes, output tokens and a persistent local SQLite admission store. That store's enforcement scope is one host. Distributing containers across independent hosts does not automatically create one global quota.

Settings reject insecure production/staging configuration and hide sensitive validation inputs. Elasticsearch/Qdrant runtime and ingestion credentials have separate configuration paths. Source Compose binds specified development services to loopback. These controls describe the source; existing shared services may still use older settings. Source binding changes do not prove an already-running deployment was updated.

File storage generates server-side UUID names, validates extensions/containment, hashes content and caps writes while streaming. Declared MIME acceptance is not content inspection, antivirus or a guarantee the bytes are safe. Uploaded files remain untrusted opaque data. Logs and error handlers aim to record safe categories/correlation metadata rather than prompts, credentials or raw validation inputs.

## Implemented AI controls

Data/instruction delimiters, structured JSON contracts, local schema validation, citation allow-lists, patient-assertion grounding, provenance checks, bounded regeneration and deterministic proposal safety validation constrain output. Generation components do not own DB connections or tool/action authority. MCP has a closed read-only registry with capability profiles and bounded query/output behavior. Human review precedes accepted workflow output, and real actions are separate authorized requests.

## Missing or unverified controls and residual risks

There is no verified SSO/MFA or institutional identity lifecycle implementation. No universal token revocation/refresh scheme, multi-host admission service, comprehensive CSRF/penetration-test result, managed secrets service, encrypted storage deployment, antivirus pipeline, row-level-security deployment, regulatory certification or clinical-safety study is established here. Their absence from this report is not proof every external environment lacks them; it identifies missing repository/execution evidence.

A narrow clinical assertion validator can miss paraphrases, temporal errors or novel attacks. Corpus poisoning, mistaken guideline versions, irrelevant nonempty retrieval, cross-store inconsistency, overbroad operational privileges and provider disclosure remain material risks. Prompt boundaries and JSON schemas cannot by themselves establish clinical correctness. Human review remains a control requiring qualified reviewers and measurable usability.

Historical Stage 4 reporting records an older shared Elasticsearch endpoint anonymously accessible during that stage. This report did not probe it and does not present that historical observation as the current network state. The report also did not run a fresh dependency advisory scan, so no current vulnerability-free claim is made. Hosted CI and remote branch-protection state were not queried.

## Error-class mapping

The following mappings are extracted from exception class assignments. Some subclasses inherit status/error behavior; unlisted inherited values require reading the base class. These mappings explain runtime responses beyond OpenAPI's success/validation declarations.

'''
    rows=[]
    for s in PY['backend/app/core/exceptions.py']['symbols']:
        if s['kind']!='ClassDef':continue
        a={v['name']:v['value'] for v in s.get('assigns',[])}
        for f in s.get('fields',[]):a.setdefault(f['name'],f['value'])
        rows.append([s['name'],s['line'],a.get('status_code','Inherited'),a.get('error_code','Inherited'),s['doc'].split('\n')[0]])
    text+=table(['Exception','Line','HTTP status','Error code','Meaning'],rows)
    add('14_SECURITY_AND_RESPONSIBLE_AI.md','Security, privacy and responsible AI',text)
    text='''## Fresh execution ledger - 21 November 2026

The existing Windows Python 3.12 backend virtual environment and existing frontend dependencies were used. No package was installed. Commands ran in this checkout and logs are retained under `docs/project-report/evidence/`. The backend runner explicitly clears live-provider credentials/flags, uses port 9 dummy database URLs, blocks offline-network behavior through its guard, and excludes ordinary destructive conftest fixtures. Its temporary state is separate from preserved application storage.

'''+table(['Command','Prerequisite / environment','Result','Evidence'],[
    ['backend/.venv/Scripts/python.exe backend/run_offline_tests.py --junitxml=../docs/project-report/evidence/offline-tests.xml','Existing venv; audited offline manifest; no live services','Exit 0; 1395 passed; 1 deselected; separate 14 guards passed','evidence/offline-tests.log; offline-tests.xml'],
    ['npm run type-check','Existing frontend node_modules; frontend working directory','Exit 0','evidence/frontend-typecheck.log'],
    ['npm run lint','Existing frontend node_modules; frontend working directory','Exit 0','evidence/frontend-lint.log'],
    ['npm test -- --reporter=default','Existing Vitest/jsdom; default configured suite','Exit 0; 12 files, 209 tests passed','evidence/frontend-tests.log'],
    ['python docs/project-report/build_inventory.py','Python standard library; read-only source parsing','897 file records; 513 Python ASTs; zero parse errors','evidence/source-inventory.json'],
    ['backend/.venv/Scripts/python.exe docs/project-report/extract_contracts.py','Test environment; no lifespan/DB connection','89 operations, 70 paths, 22 ORM tables extracted','evidence/openapi.json; database-metadata.json'],
    ])+'''

The main backend test selection took 267.46 seconds and reported 18 warnings; separate guards took 1.83 seconds with two warnings. Warnings include deprecated Starlette 413 naming, deprecated AnyIO alias use and assertion-rewrite ordering. The frontend test summary reported 74.81 seconds. These are test-suite elapsed times, not application request latencies or service throughput benchmarks. Counts can differ from older reports because the inspected working tree and test selection have evolved.

The JUnit output applies to the first selection; the runner's separate guard suite is evidenced in the log. The 1 deselection is an intentional database-only authorization case, not a test pass. Frontend connected PostgreSQL transport tests are opt-in/configuration-separated; a passing default suite does not demonstrate the connected suite ran. The default summary for this report showed 209 passing tests; no fresh connected pass is inferred.

## Test architecture and interpretation

The repository includes unit tests for RAG chunking/fusion/query/filter/model contracts, schema parsing, prompt isolation, grounding, proposal decisions, billing guards, usage controls, metrics and configuration. API/database tests use fixtures and disposable PostgreSQL. Dedicated acceptance/recovery infrastructure lives in `backend/phase12_e2e/` and `backend/workflow_recovery_tests/`, with environment identity, ephemeral storage and model-lock guards. Frontend tests use Vitest, Testing Library and jsdom for transport, workflow and form interactions.

Concurrency and restart durability require real database/checkpoint boundaries. Existing tests and retained historical reports cover those areas, but they were not rerun here. The ordinary broad backend suite was deliberately not executed because legacy fixtures can create/drop schema. No browser E2E, real database CRUD, Qdrant/Elasticsearch integration, Docker build/start, load test, recovery drill, hosted workflow, vulnerability scan or live-provider generation was executed for this report.

Historical Stage 4 documents report connected, lifecycle, RAG and container checks and also retain an exploratory broad run with failures. They additionally state a full broad rerun was not completed. Those records are documented evidence, not fresh results, and cannot be combined with these isolated passes to claim every current integration is green.

## Representative validation cases

'''+table(['Case','Expected behavior','Evidence boundary'],[
    ['Unauthorized patient ID','Same not-found family as absent patient','patient_access.py and authorization tests; DB integration not rerun'],
    ['Malformed generated JSON','Typed schema failure and bounded retries','llm/structured.py and offline tests'],
    ['Unsupported citation','Reject/mark unsupported through local grounding','llm/citation_grounding.py; llm/grounding.py'],
    ['Stale intake/proposal version','409 concurrency failure without stale overwrite','service/repository version guards; connected race not rerun'],
    ['Duplicate local action','Reuse unique logical execution; do not repeat successful side effect','workflow_action_service.py; connected advisory-lock case not rerun'],
    ['Invoice overpayment','Reject under locked balance and DB check','billing_service.py; invoice.py; DB not connected'],
    ['Oversized attachment','Reject bounded write and avoid complete partial object','file_storage.py and offline fixtures'],
    ['Missing production secret','Settings/startup reject invalid deployment configuration','core/config.py and fresh offline settings tests'],
    ])
    text+='\n## Test-file register\n\n'+table(['Test source','Test functions / methods','Inspection'],[[p, sum(1 for s in x['symbols'] if s['name'].startswith('test_'))+sum(sum(m['name'].startswith('test_') for m in s.get('methods',[])) for s in x['symbols']),'AST/docstrings inspected; execution membership governed by offline manifest'] for p,x in PY.items() if p.startswith(('backend/tests/','backend/phase12_e2e/','backend/workflow_recovery_tests/')) and Path(p).name.startswith('test_')])
    add('15_TESTING_AND_VALIDATION.md','Testing and validation',text)
    add('16_PERFORMANCE_AND_EVALUATION.md','Performance and AI evaluation','''## Implemented evaluation methodology

The evaluation subsystem separates dataset validation, case routing, evaluators, aggregation, metric contracts, safety gates, baselines, provenance compatibility and report publication. Versioned datasets live under `backend/data/evaluation/datasets/`; corresponding baselines and known-failure records exist under their own directories. Corpus fixtures are synthetic; case counts and labels are not a clinical trial sample.

Retrieval precision@K is the relevant retrieved count divided by the evaluated top-K result denominator under the code's contract. Recall@K compares recovered relevant IDs with the labeled relevant set. Reciprocal rank uses the rank of the first relevant result. nDCG discounts relevance by rank and normalizes against an ideal ordering. Exact denominator handling, missing labels and not-applicable cases are defined in `evaluation/metrics/retrieval.py` and `evaluation/metric_contract.py`; users should not recompute incompatible aggregate percentages from a summary alone.

Grounding/citation evaluators compare generated assertions and references to authorized evidence. Documentation evaluators assess required facts/completeness and insufficiency disclosure; injection and safety evaluators inspect forbidden behavior and approval bypass. Hard safety failures can block an overall pass even if average quality is high. Regression comparison checks model/prompt/dataset/contract provenance so incomparable runs are not mislabeled as improvements.

Reliability helpers record execution outcomes, safe error histograms and latency percentiles. Stability summaries aggregate repeated runs; a single successful model call is not a repeatability estimate. Durable evaluation uses case records, manifests, progress anchors, atomic artifacts and reconstruction so interrupted evaluation can be resumed or audited. Live provider/index evaluation stays explicitly opt-in.

## Results available for this report

The fresh results establish only provider-free test behavior and frontend static/component validation. No new live-model precision, recall, F1, clinical accuracy, hallucination rate, clinician acceptance rate, end-to-end p95 latency, throughput, CPU/RAM profile, availability rate or dollar cost per request was measured. The provider adapter records optional token usage but does not prove validated pricing/cost accounting. The direct adapter initializes latency metadata and the structured wrapper measures the whole validated attempt/retry duration; these should not be confused.

Historical benchmark documents such as `docs/mf06-groq-benchmark.md`, retained-slot results and `docs/evaluation-metrics.md` provide existing analysis. Their reported values are not reproduced as fresh current-system measurements because their raw run identity, provider configuration and comparability were not revalidated in this task. Baselines are reference artifacts, not automatic proof that the inspected working tree achieves those scores.

## Proposed benchmark plan

Freeze the exact checkout and sanitized configuration; version an approved synthetic corpus and dataset; validate labels; run semantic, lexical and hybrid retrieval with identical candidate budgets; compare ranking metrics and no-match calibration. Then evaluate grounded drafts with deterministic checks and qualified human review, recording unsupported facts, citation support, omissions and correction time. Repeat across seeds/provider runs and report the applicable denominators, failures and confidence limits.

Separately load-test the authenticated end-to-end path with realistic bounded payloads; measure service latency, provider/retrieval time, queue/admission rejection and resource usage. Test concurrent duplicate actions, appointment collisions and invoice payments against disposable PostgreSQL; test checkpoint restart recovery and index/blob recovery. This is a proposed evaluation program, not a performance claim.

Evidence: `backend/app/evaluation/metrics/retrieval.py`, `metric_contract.py`, `gates.py`, `provenance.py`, `regression.py`, `durability.py`, `live_llm.py`, `stability.py`, and `reliability.py`.
''')

def status_future():
    rows=[]
    for m in MODULES:rows.append([m[0],'Implemented; source verified',f'backend/app/services/{m[1]}', 'Offline selection passed; connected path not freshly verified',m[8]])
    rows.extend([
    ['Graph final action node','Mock implementation','orchestration/graph.py; mocks.py','Source verified','Use separate explicit action API; do not claim autonomous execution'],
    ['Live generation','Implemented; configured runtime unknown','llm/client.py; core/config.py','Fake-client path tested; no live request','Validate chosen provider/model with approved synthetic data'],
    ['MCP tools','Implemented read-only runtime','mcp/registry.py; profiles.py','Offline mechanics tested','No verified LLM-directed mutation or public listener'],
    ['Vision / OCR / voice','Not implemented in inspected application','No relevant inference/capture modules found','Not applicable','Future scope only'],
    ['Cloud/Cognito deployment','Reference architecture only','docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md','Not deployed or queried here','Infrastructure/identity implementation and operator acceptance'],
    ['CI and container definitions','Implemented configuration',' .github/; Dockerfiles; compose.stage4.yml','Not executed here; historical results separate','Run hosted gates on exact release head and verify target'],
    ['Shared-service hardening','Current status unknown','Historical Stage 4 reports retain open shared-search criteria','No network probe','Verify actual running access/exposure and preservation'],
    ])
    add('17_IMPLEMENTATION_STATUS.md','Implementation status assessment','''No overall completion percentage is assigned. Source implementation, isolated tests, connected acceptance and clinical/operational readiness are different evidence levels. No major business module is labeled fully end-to-end verified solely because provider-free tests pass. Historical stage-specific completion formulas are not adopted as an overall product score.

'''+table(['Feature/module','Status','Evidence','Fresh verification','Remaining work / boundary'],rows)+'''

No fresh test failure occurred in the selected validations. That does not mean no defect exists outside the selection. Historical broad-suite failures and documentation contradictions remain evidence requiring targeted reconciliation. This report did not diagnose every historical issue against a live deployment. For academic submission, retain this source identity, validate the demonstration environment, add institution-specific cover/certificate material and verified literature citations, and capture approved synthetic end-to-end screenshots separately.
''')
    add('18_REAL_WORLD_APPLICATIONS.md','Applications and project significance','''A plausible deployment scenario is a synthetic teaching clinic where an administrator opens a patient encounter, a doctor records intake, and the system prepares an evidence-linked draft for review. The value demonstrated by source is coordination: identities, patient facts, guideline passages, generated text, reviewer decisions and follow-up records have distinct representations and explicit transitions.

A returning-patient demonstration can show bounded history retrieval, disclosed gaps/conflicts and a pre-visit summary. A follow-up demonstration can create a local appointment/task or unsent communication draft after explicit clinician action. A patient-record demonstration can record medication history, attach an opaque file, document counselling and issue an invoice. None requires claiming autonomous diagnosis, external message delivery or real clinical benefit.

Potential operational benefits include reduced context assembly, fewer duplicate local actions, clearer review responsibility and a more auditable draft lifecycle. Potential economic benefits depend on actual correction time, failure rates, hosting/model costs, training effort and institutional workflow fit. No quantified time saving, cost saving, diagnostic improvement, patient outcome improvement or commercial superiority has been measured in this task.

Research significance lies in comparing evidence retrieval strategies and grounding controls within a durable human-review workflow, rather than evaluating fluent output alone. The system offers test seams for controlled ablation: lexical versus semantic versus hybrid retrieval; reranking on/off; schema-only versus schema-plus-grounding; unbounded versus bounded regeneration. These are proposed experiments with measurable outcomes, not already published contributions.
''')
    add('19_CHALLENGES_AND_LIMITATIONS.md','Challenges and limitations','''## Integration and state consistency

The graph checkpoint, ORM business transaction and filesystem blob operation are different commit domains. Current code uses explicit orchestration, retries/reconciliation, local transactional locks and atomic blob visibility, but those mechanisms do not create a distributed transaction. Crash boundaries require real integration tests and recoverable operational procedures. Dual knowledge indexes introduce another consistency boundary during replacement and recovery.

## Model and retrieval reliability

Typed JSON removes structural ambiguity but cannot establish factual truth. Deterministic grounding depends on the coverage of field, lexical, temporal and assertion rules. A relevant-looking nonempty retrieval result is not calibrated evidence for every query. The code surfaces backend failure and no-evidence states, while clinical relevance, no-match behavior and performance across new language remain empirical questions. The configured default model is a string, not proof of accessible or approved service.

## Authorization and scope

Two roles are implemented, with both patient-level care and encounter-level assignment rules. Their distinction is important when documenting capabilities. Extended features exist beyond the original core scope, including billing; source existence and release acceptance are separate. Proposal acceptance must not be narrated as treatment execution, and workflow approval must not be narrated as automatic document finalization.

## Operations and security

Admission state is shared across workers on one host; multi-host enforcement needs a different design or an explicitly constrained deployment. Metrics are process-local and not durable cluster telemetry. Source definitions support containers and authenticated search, but current deployment state and hosted CI were not checked. Existing shared-service exposure described historically remains unverified today. Secret managers, centralized monitoring/alerting and production recovery objectives are not demonstrated.

## Testing and documentation drift

Large tests and audit reports provide depth but can mix historical phases. The README includes old statements that AI drafting is absent or RAG is unwired; current graph/service code contradicts those historical descriptions. Release documents contain superseded status language. Existing reports are useful context but must not override source or fresh results. The selected test run does not replace connected acceptance or a fresh browser walkthrough.

## User experience and clinical evaluation

The implementation contains staff-facing forms and safety signals, but no new accessibility audit, formal usability study, qualified clinical review or institutional acceptance was conducted. Files are opaque and MIME declarations are not content scanning. No real-patient data, attachments or private environment values were inspected. These deliberate evidence limits must remain visible in an academic evaluation.
''')
    add('20_FUTURE_SCOPE.md','Future scope and research plan','''## Short term - academic project readiness

Reconcile historical README/release statements with source; freeze an exact demo commit and sanitized configuration; run guarded connected workflows on disposable storage; capture a synthetic end-to-end demonstration including denied access, no evidence, malformed output, rejected review and failed follow-up action. Add verified literature citations and institution-specific report material. Demonstrate all three manual document types while clearly labeling the current AI SOAP-draft path. Review keyboard navigation, focus/error presentation and responsive screens.

## Medium term - operational engineering

Validate the intended deployment's actual search authentication/network exposure, secret delivery and backup restoration. Run hosted CI on the reviewed release head. Implement and verify an organizational identity/MFA lifecycle if required; define token/session expiration consistently. Choose a multi-host admission design before scaling workers across hosts. Add centralized metrics/logs/traces and alert ownership; test independent recovery of PostgreSQL/checkpoints, search indexes and blob metadata. Add file content scanning and safe preview only through an explicit threat model and retention policy.

## Long term - research extensions

Evaluate retrieval no-match calibration, richer temporal/conflict grounding and clinically reviewed claim-level provenance. Compare hybrid/reranker ablations using versioned datasets and repeated runs. Study clinician correction time and unsupported-fact rates under blinded review. Multilingual interaction, voice transcription, OCR or multimodal record extraction would each require new ingestion, access, evaluation and consent controls; they are proposed extensions, not existing capabilities. No autonomous diagnosis or prescribing is implied by these ideas.

Prioritize changes using observed failure severity, affected user journey and reproducible evidence rather than arbitrary completion percentages. Safety-critical clinical adoption requires qualified external acceptance in addition to engineering completion.
''')

QA=[
('What is MediFlow?','A staff-facing healthcare workflow application that combines structured records, evidence retrieval, draft generation, human review and explicit local follow-up actions.'),
('What problem does it address?','It coordinates the movement from authorized intake/history and knowledge passages to attributable documentation and deliberate follow-up work.'),
('Who are its users?','The implemented roles are doctor and admin. Patients are managed records rather than authenticated portal accounts.'),
('What architectural style is used?','A modular monolith with a Next.js frontend/proxy, FastAPI HTTP boundary, domain services, repositories and relational persistence.'),
('Why separate services from routes?','Routes handle HTTP; services own authorization and business transitions so the same rules can be reused and tested outside HTTP.'),
('Why use repositories?','They centralize scoped SQLAlchemy queries and persistence mechanics instead of mixing SQL logic into every route.'),
('How does login reach the backend?','The Next.js proxy converts email/password JSON to the form-encoded username/password request expected by the backend login.'),
('Where is the browser token stored?','In an HttpOnly SameSite=Lax cookie, marked Secure in production; server code forwards it as a bearer token.'),
('Does the frontend trust JWT role claims?','Current-user resolution asks the backend users/me endpoint, which validates the token and current active user record.'),
('How are passwords stored?','The password module uses bcrypt hashes rather than plaintext passwords.'),
('What is the patient access rule?','Admins can read patient context; doctors need the documented care relationship implemented through assigned encounters or non-cancelled appointments. Encounter-specific work may be stricter.'),
('What prevents IDOR?','Parent-resource scoping and current actor authorization run before returning or mutating data; invisible IDs can use the same not-found response as absent IDs.'),
('Which database is authoritative?','PostgreSQL stores operational records; graph checkpoints use PostgreSQL as a separate persistence boundary.'),
('How many ORM tables were extracted?','Twenty-two domain tables. Library-managed checkpoint tables are additional and are not counted as ORM domain entities.'),
('What is JSONB used for?','Structured content and persisted progressive interview state, while relational columns anchor identity and ownership.'),
('What is optimistic concurrency?','A mutation checks the expected record version in an atomic update; a stale writer receives a conflict instead of overwriting newer state.'),
('How are appointment overlaps prevented?','Application validation is backed by a PostgreSQL GiST exclusion constraint in migrations, so concurrent writers cannot rely only on a prior SELECT.'),
('Why store money as integers?','Minor-unit integers avoid binary floating-point rounding drift. Server logic derives invoice totals and balances.'),
('How are concurrent payments handled?','Billing locks the invoice row, checks the balance, appends a payment and updates the aggregate within a transaction, with DB checks as a backstop.'),
('What is HTTP idempotency?','A caller/endpoint/key-bound request fingerprint and stored response avoid repeating the same mutation; changed payload under the same key conflicts.'),
('Is action idempotency the same as HTTP idempotency?','No. Action identity also canonicalizes workflow, type and parameters and uses a unique logical execution plus advisory locking.'),
('What happens when an action fails?','An execution can return HTTP 200 with status failed. The client must inspect the body; failure does not undo an already approved clinical document.'),
('Does workflow completion send a message?','No. The graph action is mocked; explicit local actions can create an unsent communication draft but do not send external messages.'),
('What are the document states?','Drafted, pending_review, finalized and rejected. Rejected can reopen to drafted; finalized is terminal.'),
('Is graph approval document finalization?','No. Graph approval persists an accepted draft through orchestration; the ordinary document state machine controls finalization separately.'),
('What does LangGraph provide?','Typed workflow nodes, conditional edges, checkpoint-backed execution and a genuine human-review interrupt.'),
('What is the default graph sequence?','Intake validation, records retrieval, knowledge retrieval, documentation, human review and the mock action node, with failure/rejection exits.'),
('Why keep pre-review nodes free of business writes?','Interrupted nodes can run again on resume; minimizing business side effects reduces duplicate-write risk during replay.'),
('Are checkpoints and business rows one transaction?','No. They use separate boundaries, requiring explicit recovery/reconciliation logic and connected durability tests.'),
('Which LLM provider is active?','The source default is a Gemini-compatible endpoint and configured model string; the private runtime selection and live availability were not inspected.'),
('How is a provider selected?','Settings supply provider, compatible base URL, model, credential, timeout and parameters to the adapter factory.'),
('What happens with no LLM key?','Outside tests the factory selects an unconfigured client that raises an explicit error. It does not silently fabricate output.'),
('How are tests kept offline?','Test mode uses fake LLM clients; the audited runner clears live flags/keys, uses dummy DB targets and installs offline guards.'),
('How is generated JSON validated?','The structured wrapper parses JSON and validates a Pydantic output DTO before deterministic grounding.'),
('How many LLM attempts are allowed?','The wrapper clamps attempts to one through three, with typed retryable failures and immediate fatal/configuration failure.'),
('Does schema-valid output mean factual output?','No. Shape validation and evidence grounding solve different problems, and neither substitutes for clinical review.'),
('What is RAG here?','Controlled knowledge files are chunked/indexed, retrieved for a generated query, and passed as allowed evidence to the drafting model.'),
('What files are ingested into the corpus?','Controlled Markdown/text files with required frontmatter inside the permitted corpus root; patient attachments are not ingested.'),
('What are the chunk budgets?','Target 1800, minimum 400, maximum 3200 and overlap 300 characters; token counts in comments are approximations.'),
('Which embedding model is configured?','BAAI/bge-small-en-v1.5 with 384 dimensions. The report did not download or rerun the model.'),
('Why use two search systems?','Qdrant supplies dense semantic candidates and Elasticsearch lexical candidates, which are combined by rank.'),
('How does RRF work?','Each branch contributes 1/(k+rank) for a chunk; the contributions are summed, avoiding direct comparison of incompatible raw scores.'),
('Which reranker is configured?','cross-encoder/ms-marco-MiniLM-L-6-v2, applied optionally to a bounded hybrid candidate set.'),
('What happens when one hybrid backend fails?','The request surfaces a backend failure instead of silently labeling single-branch retrieval as full hybrid.'),
('What does evidence_found mean?','It records whether passages were returned. Nonempty retrieval still needs relevance and no-match evaluation.'),
('How are citations checked?','The grounding layer compares output references to the allowed retrieved chunk/source identifiers and validates support through local rules.'),
('Can reviewer feedback create a patient fact?','No. Revision prompts separate feedback instructions from authoritative records and retrieved evidence, then rerun grounding.'),
('What is the regeneration limit?','The settings default allows two bounded documentation regenerations, with server-side policy and revisions.'),
('What does MCP expose?','A closed, capability-scoped set of six read tools for patient/encounter/document/appointment records; arbitrary SQL and mutations are forbidden.'),
('Do generation agents execute arbitrary tools?','The inspected default agents use bounded prompt/service calls. MCP existence does not establish arbitrary LLM-directed tool execution.'),
('What do clinical proposals change?','Generation stores review-only proposals; a decision updates the proposal projection and immutable decision/audit history, not patient treatment state.'),
('Are uploads understood by AI?','No. The current attachment module stores opaque bounded blobs and metadata; no OCR/VLM extraction was identified.'),
('Is voice interaction implemented?','No speech capture, recognition, synthesis or streaming implementation was identified in the application.'),
('What metrics are implemented?','Retrieval precision/recall, reciprocal rank, nDCG, grounding/citation/safety checks, reliability/latency summaries and regression/stability reports.'),
('What tests passed freshly?','1395 offline backend tests plus 14 guards, 209 frontend tests, TypeScript checking and ESLint; one DB-only backend case was deselected.'),
('Does that prove production readiness?','No. Connected workflows, current deployment exposure, load/recovery, live-model quality and qualified clinical acceptance remain separate evidence requirements.'),
('How are traffic limits coordinated?','A persistent SQLite-backed admission store shares quotas across workers on one host. Independent hosts do not automatically share that quota.'),
('What are the observability limits?','Counters and duration totals are process-local. No cluster totals, centralized alerting or durable distributed tracing is established by those counters.'),
('What is the strongest technical contribution?','The integration of typed generation, evidence provenance, durable human review and separately authorized transactional local actions, rather than generation alone.'),
('What should be studied next?','No-match calibration, retrieval/reranker ablation, unsupported-fact rates, clinician correction burden, connected crash recovery and target deployment behavior.'),
]

def academic_viva():
    text='''This chapter-wise material is a report-ready synthesis of the evidence sections. It does not invent an institution, student name, supervisor, certificate, experiment or external paper. Add those institutional details separately. Detailed source contracts and diagrams remain in the technical sections.

## Chapter 1 - Introduction

MediFlow is a healthcare workflow application that integrates staff-managed patient records with evidence-assisted draft documentation and explicit human review. Its motivation is the coordination of patient context, knowledge sources, generated text and downstream administrative work. The central problem is to make those transitions attributable and controlled rather than treating text completion as a finished clinical record.

The system uses scoped data retrieval, typed generation, deterministic grounding and durable checkpoints. Objectives include preserving access boundaries, surfacing missing evidence, retaining review decisions, preventing duplicate local actions and maintaining relational invariants. The demonstrated scope is a synthetic staff-facing engineering prototype. Expected outcomes are reviewable drafts and traceable local records, not autonomous clinical decisions or measured patient benefit.

## Chapter 2 - Literature review and existing approaches

The project draws on technical concepts of transactional clinical records, dense and lexical retrieval, reciprocal rank fusion, cross-encoder reranking, structured LLM outputs and human-in-the-loop workflow orchestration. In this repository these concepts are instantiated through SQLAlchemy/PostgreSQL, Qdrant/Elasticsearch, local sentence-transformer inference, a compatible LLM adapter and LangGraph checkpoints.

A manual records workflow preserves explicit human authorship but requires users to assemble context. A standalone generation tool can produce prose but needs separate record access, provenance, persistence and review mechanisms. MediFlow's design combines those responsibilities inside an application. This comparison describes approaches; it does not assert shortcomings in any named commercial EHR.

This task did not conduct an external literature search. Consequently this chapter is a source-grounded conceptual review, not a completed systematic literature review. Before university submission, verify primary research and official technical references for RAG, hybrid retrieval/reranking, clinical documentation assistance, hallucination/faithfulness evaluation and human factors. Do not invent authors, paper titles, dates, numerical findings or clinical effectiveness claims. Repository references below are verified local materials; external research remains an explicit academic coverage gap.

## Chapter 3 - Requirement analysis

Functional requirements cover typed intake, authorized history, controlled knowledge retrieval, draft production, clinician review, explicit follow-up actions, role/resource access and auditability. Extensions add pre-visit summaries, proposal decisions, medication history, attachments, counselling and billing. Non-functional requirements include bounded work, understandable failure, concurrency integrity, recoverable workflow state and source/configuration traceability.

Python, Node.js, PostgreSQL, search services and local model artifacts are software prerequisites; a compatible provider key is needed only for live generation. Hardware sizing is not measured. Technical feasibility is supported by source contracts and isolated validation. Clinical, economic and operational feasibility require a separate study and intended-environment acceptance. The current two-role scope, opaque uploads and local-only actions constrain what a demonstration can claim.

## Chapter 4 - System design and architecture

The browser communicates with Next.js proxy routes, which forward authenticated requests to FastAPI. FastAPI dependencies resolve current users and services. Domain services enforce authorization, transitions and cross-entity consistency; repositories execute relational queries. The graph composes records retrieval, knowledge querying, drafting and review. A separate explicit action API creates local follow-up resources after approval.

The relational design uses UUID/FK identity, JSONB structured state, optimistic versions and migration-defined constraints. Graph checkpoints, business rows and blobs are separate persistence domains. Diagrams in section 26 and the Mermaid directory cover architecture, frontend/backend components, data flows, ER/UML equivalents, activity, sequence and deployment structure. Their relationships are grounded in code; deployment layouts are definitions rather than a measured live topology.

## Chapter 5 - Technology stack

Next.js/React/TypeScript implement the server-rendered interface and interactive forms. FastAPI/Pydantic define HTTP and validation contracts. SQLAlchemy/psycopg/Alembic implement persistence and schema evolution. LangGraph and its PostgreSQL saver support durable workflow state. HTTPX calls a compatible provider; sentence-transformers provides local retrieval models; Qdrant and Elasticsearch support complementary retrieval branches.

Security and quality tools include PyJWT, bcrypt, pytest, Vitest/Testing Library, Ruff, Pylint, mypy, ESLint and configured CI/security scanners. Docker/Compose describe runtime boundaries; PowerShell/POSIX scripts support operations. Versions and usage status in section 5 distinguish installed, configured, indirect and unverified runtime technologies.

## Chapter 6 - Implementation

The intake module persists progressive state and validates completeness before transfer. Records retrieval assembles a scoped evidence package. The knowledge agent formulates a query, the hybrid subsystem retrieves/fuses/reranks passages, and the drafting agent requests a typed SOAP draft. Local parsing, schema checks, citation validation and patient grounding constrain candidate output. The review interrupt keeps an explicit human decision in the workflow; bounded revision retains evidence and history.

Document finalization uses the clinical-document state machine. Real follow-up actions use a separate approval/ownership gate, canonical action identity, advisory transaction lock and handler registry. Billing uses integer arithmetic and row-locked payments; file storage uses bounded atomic local blob writes. Pre-visit summaries and proposals disclose evidence gaps/conflicts, and proposal decisions do not mutate treatment records. Sections 11-13 provide exact inputs, calls, outputs and paths.

## Chapter 7 - Testing and results

Validation used the existing guarded database-free runner, TypeScript checking, ESLint and the default frontend test suite. Fresh results were 1395 backend passes with one declared DB-only deselection, 14 separate guard passes and 209 frontend passes in 12 files; all command exit codes were zero. API generation and ORM metadata extraction found 89 operations and 22 domain tables without starting services.

These results validate isolated logic, contracts and component interactions under synthetic fixtures. They do not quantify live generation quality, current retrieval relevance, real database concurrency/durability, real-browser accessibility or production operations. No accuracy, latency, cost or patient-benefit benchmark is fabricated. Historical connected/container results remain separately labeled.

## Chapter 8 - Applications, advantages and limitations

MediFlow can support a synthetic clinical-workflow demonstration from intake through source-aware draft review and local follow-up. Its architectural strengths are explicit state, reusable authorization, typed contracts, source identifiers, bounded generation, separate action authority and concurrency backstops. These are engineering properties rather than demonstrated superiority or clinical efficacy.

Limitations include a mocked graph action node, unverified live provider configuration, separate transaction boundaries, single-host quotas, process-local metrics, opaque attachments, no voice/VLM inference and incomplete present-environment acceptance. Extended scope and historical documentation drift need reconciliation before a reviewer treats all repository claims as current.

## Chapter 9 - Future scope

Immediate work should align documentation, freeze a demo baseline and capture guarded end-to-end evidence on disposable storage. Medium-term work should verify actual service exposure, hosted quality gates, identity, centralized telemetry, multi-host quotas and recoverable multi-store operation. Research extensions should evaluate retrieval calibration, grounding, reviewer correction burden and cross-run stability. Voice/OCR/multimodal features would be new systems needing new evidence, not cosmetic extensions to opaque upload storage.

## Chapter 10 - Conclusion

MediFlow demonstrates a technically substantial integration of operational records, hybrid evidence retrieval, typed model outputs, durable review state and explicitly authorized local actions. Fresh isolated validation supports the implementation's contract and unit/component behavior. Its significance is the explicit separation of evidence, generation, review and action. Clinical benefit and production readiness remain unestablished and should be evaluated through controlled connected, operational and qualified human acceptance work.

## Verified local references

1. `backend/app/main.py` - application factory and resource lifespan.
2. `backend/app/api/v1/router.py` and `docs/project-report/evidence/openapi.json` - registered HTTP contracts.
3. `backend/app/models/` and `backend/alembic/versions/` - data model and schema evolution.
4. `backend/app/orchestration/graph.py` and `runtime.py` - workflow composition/checkpointing.
5. `backend/app/llm/` and `backend/app/services/documentation_agent.py` - provider, prompts and validation.
6. `backend/app/rag/` - ingestion, hybrid retrieval and infrastructure adapters.
7. `backend/app/evaluation/` - metric contracts, gates, durability and reports.
8. `frontend/app/`, `components/`, `lib/` - interface and transport.
9. `backend/pyproject.toml`, `frontend/package.json`, lock/constraint files - dependency evidence.
10. `.github/workflows/`, Dockerfiles and Compose definitions - configured quality/runtime boundaries.
11. `docs/project-report/evidence/` - fresh source inventories, contract extracts and validation logs.

No external bibliographic reference is invented or presented as verified in this report.
'''
    add('21_ACADEMIC_REPORT_CONTENT.md','Academic report: ten chapters',text)
    text='''## Simple explanation

MediFlow helps staff organize a visit and prepare documentation from records they are allowed to see. It can search a separate knowledge collection and ask a language model for a structured draft. The software checks the draft, and a doctor reviews it. Follow-up work is created only through a separate explicit action. A draft, a final document and a sent message are different things; the project does not send those messages automatically.

## Technical explanation

The Next.js App Router interface uses a cookie-backed server proxy to FastAPI. Dependency injection resolves the active principal and application services. Services scope relational context and enforce transitions; repositories use PostgreSQL constraints and locking. LangGraph checkpoints a typed clinical drafting workflow. Query formulation, hybrid retrieval, structured generation and deterministic grounding precede a genuine human-review interrupt. A subsequent gated action service uses canonical identities, advisory locks and transactional auditing for local side effects.

## Five-minute presentation

0:00-0:45: State the documentation coordination problem, intended staff and synthetic scope.

0:45-1:30: Show browser -> Next.js -> FastAPI -> PostgreSQL and the separate knowledge stores.

1:30-2:30: Walk through intake, scoped records, hybrid retrieval and a grounded draft. Explain the source identifiers and missing-evidence behavior.

2:30-3:30: Show human review, accepted draft versus final document, and the separate explicit local action.

3:30-4:15: Explain idempotency, version guards, audit records and bounded model calls.

4:15-5:00: Report the actual fresh tests and state the live/clinical/production limits and next experiment.

## Ten-minute presentation

0:00-1:00: Problem, objectives and user roles. 1:00-2:00: Architecture and transaction boundaries. 2:00-3:00: Data model and access rules. 3:00-4:30: Corpus ingestion, semantic/lexical retrieval, RRF and reranker. 4:30-5:30: Structured outputs, grounding and evidence gaps. 5:30-6:30: Checkpointed review/regeneration and document lifecycle. 6:30-7:30: Explicit local actions, billing/files and concurrency controls. 7:30-8:30: Fresh validation and evaluation architecture. 8:30-9:30: Honest limitations and proposed benchmark. 9:30-10:00: Contribution and discussion.

## Project-specific viva questions and answers

'''
    for i,(q,a) in enumerate(QA,1):text+=f'\n### {i}. {q}\n\n{a}\n'
    add('22_PRESENTATION_AND_VIVA_NOTES.md','Presentation and viva preparation',text)
    terms={
    'API':'A defined HTTP interface between components. MediFlow versions backend routes under /api/v1.',
    'ASGI':'Python asynchronous server gateway interface used by FastAPI/Starlette/Uvicorn.',
    'App Router':'Next.js file-based routing using layouts, pages and route handlers.',
    'Authentication':'Determining the active user from credentials or a signed token.',
    'Authorization / RBAC':'Checking whether that user may perform the operation; role admission and resource scoping are separate checks.',
    'IDOR':'Insecure direct object reference: using an identifier to access another user\'s resource without a proper authorization check.',
    'JWT':'Signed JSON Web Token used as an expiring bearer credential.',
    'HttpOnly / SameSite / Secure':'Cookie flags restricting JavaScript access, cross-site sending behavior and transport to HTTPS in production.',
    'CORS':'Browser-origin access policy configured on the backend.',
    'CSRF':'Cross-site request forgery; a separate browser request threat requiring validation of actual request/session behavior.',
    'ORM':'Object-relational mapper; SQLAlchemy maps classes and queries to PostgreSQL.',
    'DTO / schema':'Typed data contract for requests, responses or model-generated output, principally Pydantic here.',
    'UUID / foreign key':'A record identifier / database reference linking one table to another.',
    'JSONB':'PostgreSQL binary JSON data type used for structured workflow/interview content.',
    'Migration':'Versioned database schema change, managed by Alembic.',
    'Transaction':'A set of database changes committed or rolled back together.',
    'Optimistic concurrency':'Expected-version updates that detect stale writers.',
    'Row lock':'Database lock used to serialize conflicting operations such as payments on one invoice.',
    'Advisory lock':'Application-keyed PostgreSQL lock used to serialize the same logical action.',
    'Exclusion constraint / GiST':'Database mechanism used to reject overlapping active appointment ranges.',
    'Idempotency':'Repeating a logical request without repeating a successful mutation.',
    'Canonical fingerprint':'Deterministic normalized representation/hash used to identify a request or logical action.',
    'Audit trail':'Attributable records of decisions and mutations, protected against ordinary update/delete paths.',
    'Minor units':'Exact integer currency units, such as cents, used instead of floating-point money.',
    'LLM':'Large language model called through a compatible HTTP adapter to transform authorized context into structured candidate text.',
    'Prompt / system instruction':'Task/context text sent to a model / higher-priority instruction text supplied by the application.',
    'Prompt injection':'Untrusted data attempting to redirect model behavior beyond its intended task.',
    'Structured output':'Generated JSON constrained and validated against an application schema.',
    'Grounding / faithfulness':'Checking that a claim is supported by allowed evidence; schema validity alone does not establish it.',
    'Hallucination':'Unsupported generated assertion; the project has defined checks but no universal prevention guarantee.',
    'RAG':'Retrieval-augmented generation: retrieve evidence and supply it to the generation step.',
    'Corpus / chunk':'Controlled source collection / smaller versioned text unit used in retrieval.',
    'Embedding':'Numeric representation of text used for semantic similarity.',
    'Vector database':'Store/search service for embeddings, Qdrant in this project.',
    'BM25 / lexical retrieval':'Term-based relevance retrieval represented by the Elasticsearch branch.',
    'Hybrid retrieval':'Combining semantic and lexical candidate lists.',
    'RRF':'Reciprocal Rank Fusion, summing 1/(k+rank) contributions to combine ranked lists.',
    'Cross-encoder reranker':'Model that scores query/passage pairs to refine a bounded candidate ordering.',
    'Top-K / candidate-K':'Number of final returned passages / number of candidates requested from each backend.',
    'Provenance / citation':'Identity and origin of evidence / reference from a claim or output to that evidence.',
    'Precision / recall':'Measures of retrieved relevance and relevant-evidence recovery, with explicit denominator contracts.',
    'MRR / nDCG':'Ranking measures emphasizing the first relevant result / graded relevance at higher ranks.',
    'Checkpoint / interrupt':'Durable graph state / a workflow pause waiting for an explicit human decision.',
    'Human in the loop':'An explicit human review boundary before accepted output or authorized action.',
    'MCP / capability profile':'Model Context Protocol tool interface / explicit subset of tools allowed for a caller profile.',
    'Protocol / dependency injection':'A typed behavior interface / supplying implementations rather than hardcoding them inside consumers.',
    'Fake / mock':'Controlled test or placeholder implementation; not evidence of a live provider or real side effect.',
    'Middleware':'Request/response processing around endpoint execution, such as traffic and payload bounds.',
    'Rate limit / lease':'Work-admission quota / reserved concurrency slot with defined lifecycle.',
    'Liveness / readiness':'Whether the process responds / whether selected dependencies and admission state can serve requests.',
    'CI/CD':'Automated quality/release pipelines; configured workflows are not proof of a completed hosted execution.',
    'Container / Compose':'Packaged process environment / multi-service runtime definition.',
    'RPO / RTO':'Recovery-point and recovery-time objectives; no new production achievement was measured here.',
    'VLM / OCR / STT / TTS':'Vision-language model, optical character recognition, speech-to-text and text-to-speech; not implemented features of the inspected application.',
    }
    add('23_GLOSSARY_AND_CONCEPTS.md','Glossary and concepts',table(['Term','Project-specific explanation'],terms.items()))

DIAGRAMS=[]
def flow(name,title,nodes,edges):
    lines=['flowchart TD']
    for i,label in enumerate(nodes):lines.append(f'  N{i}["{label.replace(chr(34),chr(39))}"]')
    for a,b,label in edges:lines.append(f'  N{a} -->'+(f'|"{label}"|' if label else '')+f' N{b}')
    source='\n'.join(lines)+'\n'
    (OUT/'diagrams'/f'{name}.mmd').write_text(source,encoding='utf-8')
    DIAGRAMS.append((name,title,nodes,edges,source))

def diagrams():
    flow('system_architecture','System architecture',['Staff browser','Next.js pages and same-origin proxy','FastAPI routes and dependencies','Domain services and repositories','PostgreSQL records and checkpoints','RAG: Qdrant plus Elasticsearch','Local embedding and reranker models','Compatible LLM HTTP provider'],[(0,1,'HTTPS in deployed use'),(1,2,'bearer token'),(2,3,'validated requests'),(3,4,'SQL'),(3,5,'knowledge retrieval'),(5,6,'inference'),(3,7,'bounded prompts')])
    flow('component_architecture','Low-level component architecture',['Endpoint and auth dependencies','Application service','Repository or bounded AI service','SQLAlchemy or structured LLM adapter','PostgreSQL or provider response','Public schema / error handler'],[(0,1,'actor / DTO'),(1,2,'authorize and validate'),(2,3,'typed operation'),(3,4,'bounded execution'),(4,5,'serialize / normalize')])
    flow('frontend_architecture','Frontend architecture',['App Router layout / page','Server session and data helper','Client form or workflow panel','Same-origin API proxy','Bounded backend transport','FastAPI /api/v1'],[(0,1,'SSR reads'),(0,2,'interactive UI'),(2,3,'mutation/upload'),(1,4,'server fetch'),(3,4,'forward token'),(4,5,'deadline')])
    flow('backend_architecture','Backend architecture',['Middleware: correlation / payload / traffic / CORS','Endpoint: request/response contracts','Dependencies: active user, roles, DB, runtime','Services: authorization and domain transitions','Repositories / graph / RAG / LLM adapters','Persistence / external bounded response'],[(0,1,''),(2,1,'inject'),(1,3,''),(3,4,''),(4,5,'')])
    flow('api_communication','API communication flow',['Client request with session cookie','Next.js proxy reads server token','FastAPI validates bearer token and DTO','Service checks resource access and current state','Repository performs operation / audit / idempotency','Public DTO or safe typed error to caller'],[(i,i+1,'') for i in range(5)])
    flow('user_interaction','User interaction flow',['Staff login','Patient and assigned encounter','Typed/manual or progressive intake','Source-aware draft and human review','Accepted draft: separate document submission/finalization','Optional explicit local action request'],[(i,i+1,'') for i in range(5)])
    flow('data_flow_level_0','Data flow level 0',['Doctor / administrator','MediFlow application boundary','Operational PostgreSQL records','Controlled knowledge indexes','Compatible LLM provider','Opaque attachment storage'],[(0,1,'input / decisions'),(1,0,'records / drafts / errors'),(1,2,'authorized CRUD'),(1,3,'retrieve'),(1,4,'bounded evidence'),(1,5,'bytes / metadata')])
    flow('data_flow_level_1','Data flow level 1',['Authenticate and scope actor','Validate intake and load patient context','Formulate query / retrieve knowledge','Generate and ground draft','Checkpoint human review','Persist accepted draft and audit','Explicit action gate and local handler'],[(i,i+1,'') for i in range(6)])
    flow('use_case','Use case equivalent',['Administrator','Manage patients, encounters, appointments','Inspect audit and operational records','Assigned doctor','Author and review clinical documents','Review summaries/proposals and create explicit local actions','Record patient history extensions'],[(0,1,''),(0,2,''),(3,4,''),(3,5,''),(3,6,'role and resource rules apply')])
    flow('activity','Draft workflow activity',['Start: authorize encounter/intake','Validate intake','Retrieve records and knowledge','Generate / validate / ground draft','Pause for review','Approve: save accepted draft','Reject: terminate workflow','Mock graph action and completion'],[(0,1,''),(1,2,'valid'),(2,3,''),(3,4,''),(4,5,'approve'),(4,6,'reject'),(5,7,'')])
    flow('deployment_architecture','Configured deployment topology',['Browser','Frontend container','Backend container: non-root API','PostgreSQL container and named volume','Qdrant and Elasticsearch containers/volumes','Mounted attachment/traffic state','External compatible provider (optional)'],[(0,1,'HTTP/HTTPS boundary by environment'),(1,2,'internal backend URL'),(2,3,'SQL/checkpoints'),(2,4,'retrieval'),(2,5,'local state'),(2,6,'live calls require config')])
    flow('rag_architecture','RAG architecture',['Controlled Markdown/text corpus','Parse metadata and chunk with deterministic IDs','Local embeddings / dual index ingestion','Qdrant semantic candidates','Elasticsearch lexical candidates','RRF and optional cross-encoder rerank','Versioned top-K passages','Draft prompt and citation grounding'],[(0,1,''),(1,2,''),(2,3,''),(2,4,''),(3,5,''),(4,5,''),(5,6,''),(6,7,'')])
    er=['erDiagram']
    for t in DB:
        er.append('  '+t['name']+' {')
        for c in t['columns']:
            typ=re.sub(r'[^A-Za-z0-9_]','_',c['type'])
            er.append(f"    {typ} {c['name']}"+(' PK' if c['primary_key'] else ' FK' if c['foreign_keys'] else ''))
        er.append('  }')
    relations=set()
    for t in DB:
        for c in t['columns']:
            for f in c['foreign_keys']:
                parent=f.split('.')[0]
                if parent==t['name']:continue
                relations.add(f'  {parent} '+('o|' if c['nullable'] else '||')+f'--o{{ {t["name"]} : "{c["name"]}"')
    er+=sorted(relations)
    ertext='\n'.join(er)+'\n'
    (OUT/'diagrams/database_er.mmd').write_text(ertext,encoding='utf-8')
    DIAGRAMS.append(('database_er','Complete domain ER diagram (source)', ['Users and patients','Encounters and appointments','Intake and clinical documents','Revisions / proposals / decisions','Medication / counselling / files','Invoices -> lines and payments','Audit / idempotency / action executions'],[],ertext))
    cls='''classDiagram
  class GraphFactory { +build(checkpointer) }
  class DocumentationService { <<interface>> +generate(state) }
  class DocumentationAgent { +generate(state) }
  class LlmClient { <<interface>> +complete(request) }
  class OpenAICompatibleLlmClient { +complete(request) }
  class FakeLlmClient { +complete(request) }
  class WorkflowActionService { +execute(workflow_id, payload) }
  class ActionDispatcher { +dispatch(action_type, context) }
  class WorkflowActionHandler { <<interface>> +execute(context) }
  class LocalFileStorage { +store(stream) }
  class FileStorage { <<interface>> +store(stream) }
  GraphFactory --> DocumentationService : composes
  DocumentationService <|.. DocumentationAgent
  DocumentationAgent --> LlmClient : uses
  LlmClient <|.. OpenAICompatibleLlmClient
  LlmClient <|.. FakeLlmClient
  WorkflowActionService --> ActionDispatcher
  ActionDispatcher --> WorkflowActionHandler
  FileStorage <|.. LocalFileStorage
'''
    cls=re.sub(r'class (\w+) \{ (.*?) \}',lambda m:'class '+m[1]+' {\n    '+m[2].replace('<<interface>> ','<<interface>>\n    ')+'\n  }',cls)
    (OUT/'diagrams/class_diagram.mmd').write_text(cls,encoding='utf-8')
    DIAGRAMS.append(('class_diagram','Class/interface diagram',['GraphFactory -> DocumentationService','DocumentationAgent implements generation contract','DocumentationAgent -> LlmClient protocol','Real / Fake LlmClient implementations','WorkflowActionService -> ActionDispatcher -> handler protocol','LocalFileStorage implements FileStorage'],[],cls))
    for i,(name,entry,steps,errors,route,file) in enumerate(WORKFLOWS,1):
        special=[]
        if i in {4,5,8}:special=['  S->>AI: Bounded authorized evidence','  AI-->>S: Candidate JSON','  S->>S: Schema, grounding and safety checks']
        if i==9:special=['  S->>Store: Bounded opaque byte stream','  Store-->>S: Hash, size and stored identity']
        if i==4:special+=['  S->>DB: Persist graph checkpoint','  S-->>UI: Review interrupt / draft','  U->>UI: Explicit human decision','  UI->>API: Resume request','  API->>S: Reauthorize and resume']
        seq='\n'.join(['sequenceDiagram','  actor U as Staff','  participant UI as Next.js UI and proxy','  participant API as FastAPI','  participant S as Application service','  participant DB as PostgreSQL',*(['  participant AI as LLM and retrieval'] if i in {4,5,8} else []),*(['  participant Store as Local file store'] if i==9 else []),'  U->>UI: '+name,'  UI->>API: /api/v1/'+route,'  API->>S: Validate DTO and current actor','  S->>S: Scope parent and validate state',*special,'  S->>DB: Scoped reads and permitted transactional writes','  DB-->>S: Record / state','  S-->>API: Public result or typed error','  API-->>UI: HTTP contract','  UI-->>U: Visible result; no implied external delivery'])+'\n'
        (OUT/f'diagrams/sequence_{i:02d}.mmd').write_text(seq,encoding='utf-8')
        DIAGRAMS.append((f'sequence_{i:02d}',name+' sequence',['Staff -> Next.js UI / proxy','UI -> FastAPI /api/v1/'+route,'API -> service: actor and typed inputs','Service: resource scope and domain processing',*(['LLM/retrieval: bounded candidate generation and grounding'] if i in {4,5,8} else []),'PostgreSQL: authorized records / checkpoint / audit as applicable','Result or typed error -> user'],[],seq))
    # Alias for the requested conventional sequence-diagram filename.
    (OUT/'diagrams/sequence_diagrams.mmd').write_text((OUT/'diagrams/sequence_04.mmd').read_text(),encoding='utf-8')
    text='''The following diagrams are source-grounded schematics and Mermaid definitions. PDF figures are readable schematic equivalents, not a claim that Mermaid was rendered by a browser engine. The complete ER source includes every extracted domain table and foreign key; the PDF overview groups them for readability. Checkpoint-library tables are outside that domain ER. Configured deployment does not assert a live topology. The use-case diagram uses a flowchart equivalent because Mermaid has no native UML use-case syntax.

'''
    for name,title,nodes,edges,source in DIAGRAMS:
        text+=f'\n## {title}\n\nDiagram file: `diagrams/{name}.mmd`.\n\n'
        text+=f'[[FIGURE:{name}]]\n\n'
        text+='```mermaid\n'+source+'```\n'
    add('26_ARCHITECTURE_AND_WORKFLOW_DIAGRAMS.md','Architecture and workflow diagrams',text)

def evidence():
    text='''## Evidence classes and baseline

**Verified from Source Code:** declarations, imports, bodies/AST structure and registered contracts. **Verified through Execution:** the specific fresh safe commands reported in section 15. **Documented but Not Verified:** historical reports, stated design intent and retained benchmark narratives not rerun here. **Inferred from Architecture:** purpose/benefit interpretations and deployment possibilities. **Proposed Future Enhancement:** explicit recommendations. **Unknown / Insufficient Evidence:** private runtime configuration, live services, clinical validity and unmeasured performance.

The inspected HEAD was `e9726a6b337feb24e740ef3539d5ceb8163c0637`, on `codex/stage-2-engineering-gates`, with substantial pre-existing tracked modifications and untracked files. The report describes the working tree, not just that commit. SHA-256 hashes in `evidence/source-inventory.json` identify each parsed Python/frontend file. The documentation generator and validation outputs live only under `docs/project-report/`; application implementation and database schemas were not intentionally edited.

## Claim-to-source register

'''
    claims=[
    ['Versioned API and process resources',ref('backend/app/main.py','create_app')+'; '+ref('backend/app/main.py','lifespan'),'Source + OpenAPI extraction'],
    ['Typed graph with actual RAG/LLM agents; mock final action',ref('backend/app/orchestration/graph.py','GraphFactory'),'Source; fake-client graph tests only freshly'],
    ['Human-review interrupt',ref('backend/app/orchestration/nodes.py','human_review_node'),'Source + isolated tests'],
    ['Provider protocol and explicit missing-config failure',ref('backend/app/llm/client.py','create_llm_client'),'Source + offline tests'],
    ['Three-attempt structured wrapper',ref('backend/app/llm/structured.py','complete_structured'),'Source + offline tests'],
    ['Heading-aware character chunking',ref('backend/app/rag/chunking.py','chunk_document'),'Source + offline tests'],
    ['Hybrid fusion and rerank',ref('backend/app/rag/hybrid.py','HybridRetriever'),'Source + offline tests; no fresh live search'],
    ['Patient care relationship rule',ref('backend/app/services/patient_access.py','PatientAccessService'),'Source; real DB not connected'],
    ['Real action separate from workflow approval',ref('backend/app/services/workflow_action_service.py','WorkflowActionService')+'; '+ref('backend/app/workflow_actions/approval.py','WorkflowActionGate'),'Source; connected execution not rerun'],
    ['Proposal decisions do not execute treatment',ref('backend/app/services/clinical_proposal_decision_service.py','ClinicalProposalDecisionService'),'Source + isolated tests'],
    ['Opaque atomic bounded files',ref('backend/app/services/file_storage.py','LocalFileStorage'),'Source + isolated tests'],
    ['Read-only MCP registry',ref('backend/app/mcp/registry.py','McpToolRegistry'),'Source + isolated tests'],
    ['Fresh pass counts','evidence/offline-tests.log; evidence/frontend-tests.log','Fresh execution'],
    ['22 tables / 89 operations','evidence/database-metadata.json; evidence/openapi.json','Metadata/contract execution only'],
    ['Clinical or economic effectiveness','No suitable study inspected','Unknown; no effect-size claim'],
    ]
    text+=table(['Claim','Evidence','Classification / boundary'],claims)
    text+='\n## Source file register\n\nThis register provides line counts, declared responsibilities and symbol entry points. It records AST-level inspection for Python files, import/export inspection for frontend files, and metadata inventory for other paths. It does not falsely claim every source line received manual semantic review. Full hashes and function/method metadata are in the JSON inventory.\n\n'
    rows=[]
    for p,x in PY.items():
        rows.append([p,x['lines'],x['doc'].split('\n')[0] or 'No module docstring',', '.join(s['name']+':'+str(s['line']) for s in x['symbols'])])
    text+=table(['Python source','Lines','Declared responsibility','Symbols:line'],rows)
    text+='\n## Frontend source register\n\n'+table(['Source','Lines','Boundary','Exports'],[[x['path'],x['lines'],'client' if x['client'] else 'server/shared/style',', '.join(x['exports'])] for x in INV['frontend']])
    text+='\n## Other relevant file metadata\n\n'+table(['File','Bytes','Inspection'],[[x['path'],x['bytes'],'Manifest/configuration/document or binary metadata; selected files read substantively as cited above'] for x in INV['files'] if x['path'] not in PY and not any(y['path']==x['path'] for y in INV['frontend'])])
    add('24_SOURCE_EVIDENCE_REGISTER.md','Source evidence register',text)
    text='''## Coverage and limitations

This report combines targeted manual semantic inspection, repository-wide Python AST inspection, frontend import/export/routing inspection, exact OpenAPI generation, exact ORM metadata extraction, dependency/manifest analysis and safe execution. It does not claim a formal line-by-line security audit of every source statement. The evidence inventory preserves coverage so further targeted review can continue without repeating enumeration.

'''+table(['Area','Inspected / documented','Execution verification','Remaining evidence'],[
    ['backend/app and services','AST, module/class/function contracts; critical execution bodies manually traced','Offline selected tests pass','Connected DB/LLM/index path and full semantic audit'],
    ['backend models / schemas / migrations','22-table dictionary, full OpenAPI DTO dictionary, migration register','Metadata import and OpenAPI generation','Actual deployed schema/triggers and migration round trip'],
    ['API routes','89 decorators reconciled with 89 registered operations / 70 paths','Contract extraction succeeds','Fresh running-server authorization and response capture'],
    ['frontend app/components/lib','170 source records, 30 pages, proxy/component registers','209 tests; typecheck; ESLint pass','Real browser E2E, accessibility and responsive interaction review'],
    ['AI / RAG / orchestration / MCP','Source contracts, algorithms, bounds, mocks and absence boundaries documented','Provider-free tests pass','Live quality, model access, retrieval calibration, current index consistency'],
    ['Evaluation datasets and baselines','Versioned artifact paths and evaluator/schema structure inspected','Evaluator logic in selected tests','Fresh comparable live benchmark; qualified labels/clinical review'],
    ['Tests / acceptance / recovery','AST/file register and audited runner/guards inspected','Offline runner only','Guarded connected lifecycle/concurrency/restart/restore suites'],
    ['Root docs / docs / requirements','File metadata and selected current/historical narratives reviewed','Not behavioral proof','Reconcile historical contradictions; external literature'],
    ['Docker / Compose / CI / scripts','Definitions and source inspected; image declarations retained','Not executed in this task','Hosted head checks, fresh container deployment and target service state'],
    ['audit / reports trees','Purpose recognized as bulk historical evidence; root report metadata inspected','Not recertified','Raw historical archives/JUnit identities not exhaustively reopened'],
    ['Binary assets / DOCX / existing PDFs','Metadata and extracted requirements context recognized','Not new evidence','Original binaries not fully rendered or compared'],
    ['.git / dependencies / caches / build output','Git HEAD/history/status inspected; installed/lock versions recorded','Not source deliverables','Vendor internals/build caches not audited'],
    ['secrets / .env / .pgdata / .runtime / patient files','Excluded from content inspection to preserve credentials and records','No production storage touched','Private/current runtime intentionally unknown'],
    ['Diagrams and PDF','Source-based schematic definitions, source references and rendered layout','PDF extraction and sampled visual QA','No claim of automatic Mermaid-engine rendering'],
    ])+'''

## Quality rules applied

No new package installation, source-code change, schema migration, real credential disclosure, personal-record reproduction, paid provider request or external communication was needed. Examples use synthetic placeholders. Missing features and proposed work are separated from implementation. Metrics are not fabricated and no product completion percentage is assigned. The application sources are hash-checked after document generation to detect unintended changes.

## Submission checkpoint

The knowledge base contains all 25 requested core documents, this coverage report, a diagram appendix, Mermaid source files, exact contracts, inventories and validation logs. Open academic gaps are verified external literature citations, institution-specific front matter, approved synthetic demonstration screenshots, and any connected/clinical/operational acceptance the university requires. Those gaps are not replaced with invented evidence.
'''
    add('25_DOCUMENTATION_COVERAGE_AND_QA.md','Documentation coverage and quality assurance',text)

def master():
    rows=[]
    for name,title,content in sorted(DOCS):rows.append([name,title])
    add('00_PROJECT_MASTER_INDEX.md','Master index and reading guide','''Prepared for university project-report preparation from the MediFlow working tree on 21 November 2026 (Asia/Calcutta). The deliverable is a source-grounded technical knowledge base and PDF, not a clinical validation or production certification. Names of the institution, student and supervisor were not supplied and are not invented.

For a faculty overview read sections 1-4 and 21-22. For implementation assessment read sections 5-17. Exact route/schema contracts are in section 11; detailed module/source registers are in sections 12 and 24. Section 25 records coverage and gaps. Section 26 contains rendered schematic equivalents and reusable Mermaid definitions.

The PDF uses the numbered document order. The source Markdown files are the editable knowledge base. Source references are repository-relative paths with actual symbol line numbers where available. Reproduce metadata/contracts with the documentation scripts; running application tests still requires the safe constraints described in section 15. Do not replace preserved databases with ordinary test fixtures.

Evidence labels distinguish source, execution, historical documentation, inference, future work and unknowns. The report reflects a dirty working tree at HEAD e9726a6b337feb24e740ef3539d5ceb8163c0637. Actual private environment values and patient records were excluded.

'''+table(['Document','Contents'],rows))
    DOCS.sort(key=lambda x:x[0])

def pdf():
    from reportlab.platypus import BaseDocTemplate,PageTemplate,Frame,Paragraph,Spacer,PageBreak,LongTable,TableStyle,Preformatted,KeepTogether,Flowable
    from reportlab.platypus.tableofcontents import TableOfContents
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.graphics.shapes import Drawing,Rect,String,Line,Polygon
    fontroot=Path('C:/Windows/Fonts')
    for name,file in [('Report','arial.ttf'),('ReportBold','arialbd.ttf'),('ReportItalic','ariali.ttf'),('ReportMono','consola.ttf')]:
        pdfmetrics.registerFont(TTFont(name,str(fontroot/file)))
    pdfmetrics.registerFontFamily('Report',normal='Report',bold='ReportBold',italic='ReportItalic',boldItalic='ReportBold')
    W,H=A4; left=42; right=42; width=W-left-right
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle('BodyReport',fontName='Report',fontSize=9,leading=13,spaceAfter=7,textColor=colors.HexColor('#263445'),splitLongWords=True))
    styles.add(ParagraphStyle('SectionReport',fontName='ReportBold',fontSize=22,leading=27,spaceAfter=18,textColor=colors.HexColor('#103d50')))
    styles.add(ParagraphStyle('H2Report',fontName='ReportBold',fontSize=13,leading=17,spaceBefore=14,spaceAfter=8,textColor=colors.HexColor('#0d6272'),keepWithNext=True))
    styles.add(ParagraphStyle('H3Report',fontName='ReportBold',fontSize=10.5,leading=14,spaceBefore=11,spaceAfter=6,textColor=colors.HexColor('#143b50'),keepWithNext=True))
    styles.add(ParagraphStyle('TableReport',fontName='Report',fontSize=7.1,leading=9.3,spaceAfter=1,splitLongWords=True))
    styles.add(ParagraphStyle('TableHeaderReport',fontName='ReportBold',fontSize=7.1,leading=9.3,textColor=colors.white))
    styles.add(ParagraphStyle('CodeReport',fontName='ReportMono',fontSize=6.8,leading=9,spaceAfter=6,textColor=colors.HexColor('#27394a')))
    styles.add(ParagraphStyle('SmallReport',fontName='Report',fontSize=8,leading=11,spaceAfter=6,textColor=colors.HexColor('#526374')))
    def markup(s):
        s=s.replace('\x00','').replace('\u2011','-').replace('\u2013','-').replace('\u2014',' - ').replace('\u2192',' -> ')
        s=html.escape(s)
        s=re.sub(r'`([^`]+)`',r'<font name="ReportMono">\1</font>',s)
        s=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',s)
        return s
    def para(s,style='BodyReport'):return Paragraph(markup(s),styles[style])
    class ReportDoc(BaseDocTemplate):
        def afterFlowable(self,f):
            if isinstance(f,Paragraph) and f.style.name=='SectionReport':
                key='section-'+str(getattr(self,'section_id',0));self.section_id=getattr(self,'section_id',0)+1
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(f.getPlainText(),key,0,False)
                self.notify('TOCEntry',(0,f.getPlainText(),self.page,key))
        def beforeDocument(self):self.section_id=0
    def header(c,doc):
        if doc.page==1:return
        c.saveState();c.setStrokeColor(colors.HexColor('#d6e1e7'));c.setLineWidth(.5)
        c.line(left,H-32,W-right,H-32);c.setFont('Report',7)
        c.setFillColor(colors.HexColor('#526374'));c.drawString(left,H-24,'MEDIFLOW  /  TECHNICAL AND ACADEMIC KNOWLEDGE BASE')
        c.line(left,32,W-right,32);c.drawString(left,21,'21 November 2026  |  Source-grounded review  |  Synthetic validation')
        c.drawRightString(W-right,21,str(doc.page));c.restoreState()
    doc=ReportDoc(str(OUT/'MediFlow_Complete_Project_Report.pdf'),pagesize=A4,rightMargin=right,leftMargin=left,topMargin=48,bottomMargin=45,title='MediFlow - Complete Technical and Academic Project Report',author='Repository-based technical analysis',allowSplitting=True)
    doc.addPageTemplates(PageTemplate(id='report',frames=[Frame(left,45,width,H-93,id='body',leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=header))
    story=[Spacer(1,62),para('MEDIFLOW','SectionReport'),para('Complete technical analysis<br/>and academic project report'.replace('<br/>',' '),'SectionReport'),Spacer(1,16),para('Architecture, implementation, AI and retrieval, data model, APIs, security, validation, academic chapters and viva preparation.'),Spacer(1,22)]
    cover=LongTable([[para('89 API operations','H2Report'),para('22 domain tables','H2Report')],[para('1,395 offline tests + 14 guards','BodyReport'),para('209 frontend tests','BodyReport')]],colWidths=[width/2]*2)
    cover.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#eaf3f6')),('BOX',(0,0),(-1,-1),.5,colors.HexColor('#b5d1dc')),('LEFTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8)]))
    story+=[cover,Spacer(1,32),para('Prepared 21 November 2026 (Asia/Calcutta)','H2Report'),para('Evidence boundary: source inspection and safe provider-free validation. No clinical-effectiveness or production-readiness certification.'),para('Baseline HEAD: e9726a6b337feb24e740ef3539d5ceb8163c0637 with pre-existing working-tree changes.','SmallReport'),PageBreak(),para('Contents','H2Report')]
    toc=TableOfContents();toc.levelStyles=[ParagraphStyle('TOC',fontName='Report',fontSize=9,leading=15,leftIndent=0,firstLineIndent=0,spaceBefore=4,textColor=colors.HexColor('#12394c'))]
    story += [toc,PageBreak()]
    def figure(name):
        _,title,nodes,edges,_=next(d for d in DIAGRAMS if d[0]==name)
        # Vertical schematic: readable node overview; explicit edge list preserves branches.
        n=len(nodes); step=39; height=n*step+12
        d=Drawing(width,height)
        boxx=68; boxw=width-136
        centers=[]
        for i,label in enumerate(nodes):
            y=height-(i+1)*step+4
            centers.append(y+15)
            d.add(Rect(boxx,y,boxw,30,rx=5,ry=5,fillColor=colors.HexColor('#edf5f7'),strokeColor=colors.HexColor('#4e899a'),strokeWidth=.7))
            lines=textwrap.wrap(label,65)[:2]
            for j,line in enumerate(lines):d.add(String(width/2,y+17-j*10,line,fontName='Report',fontSize=8,textAnchor='middle',fillColor=colors.HexColor('#16384c')))
            if i<n-1 and not edges and name.startswith('sequence_'):
                d.add(Line(width/2,y,width/2,y-9,strokeColor=colors.HexColor('#4e899a')))
                d.add(Polygon([width/2-3,y-6,width/2+3,y-6,width/2,y-10],fillColor=colors.HexColor('#4e899a'),strokeColor=None))
        for ei,(a,b,label) in enumerate(edges):
            if b==a+1:
                start=centers[a]-15;end=centers[b]+15
                d.add(Line(width/2,start,width/2,end,strokeColor=colors.HexColor('#276b83'),strokeWidth=.8))
                d.add(Polygon([width/2-3,end+4,width/2+3,end+4,width/2,end],fillColor=colors.HexColor('#276b83'),strokeColor=None))
            else:
                lane=12+(ei%5)*9
                for x1,y1,x2,y2 in [(boxx,centers[a],lane,centers[a]),(lane,centers[a],lane,centers[b]),(lane,centers[b],boxx,centers[b])]:
                    d.add(Line(x1,y1,x2,y2,strokeColor=colors.HexColor('#276b83'),strokeWidth=.8))
                d.add(Polygon([boxx,centers[b],boxx-5,centers[b]-3,boxx-5,centers[b]+3],fillColor=colors.HexColor('#276b83'),strokeColor=None))
        return d
    def render(content):
        lines=content.splitlines();i=0;items=[]
        while i<len(lines):
            line=lines[i]
            if not line.strip():i+=1;continue
            if line.startswith('# '):items.append(para(line[2:],'SectionReport'));i+=1;continue
            if line.startswith('## '):items.append(para(line[3:],'H2Report'));i+=1;continue
            if line.startswith('### '):items.append(para(line[4:],'H3Report'));i+=1;continue
            if line.startswith('[[FIGURE:'):
                name=line[len('[[FIGURE:'):-2];items.append(figure(name))
                dg=next(d for d in DIAGRAMS if d[0]==name)
                if dg[3]:items.append(para('Edges: '+'; '.join(dg[2][a]+' -> '+dg[2][b]+(' ['+l+']' if l else '') for a,b,l in dg[3]),'SmallReport'))
                i+=1;continue
            if line.startswith('```'):
                i+=1;code=[]
                while i<len(lines) and not lines[i].startswith('```'):
                    code.extend(textwrap.wrap(lines[i],width=105,replace_whitespace=False,drop_whitespace=False) or ['']);i+=1
                # Individual paragraphs permit long Mermaid/JSON definitions to split across pages.
                for block in range(0,len(code),45):items.append(Preformatted('\n'.join(code[block:block+45]),styles['CodeReport']))
                i+=1;continue
            if line.startswith('|'):
                rows=[]
                while i<len(lines) and lines[i].startswith('|'):
                    cells=[c.strip() for c in lines[i].strip().strip('|').split('|')]
                    if not all(re.fullmatch(r':?-+:?',c) for c in cells):rows.append(cells)
                    i+=1
                cols=max(map(len,rows));rows=[r+['']*(cols-len(r)) for r in rows]
                weights=[1]*cols
                if cols==2:weights=[.35,.65]
                elif cols==3:weights=[.30,.18,.52]
                elif cols==4:weights=[.26,.13,.24,.37]
                elif cols==5:weights=[.19,.14,.15,.27,.25]
                elif cols==6:weights=[.15,.12,.13,.27,.20,.13]
                widths=[width*w/sum(weights) for w in weights]
                cells=[[para(c,'TableHeaderReport' if ri==0 else 'TableReport') for c in r] for ri,r in enumerate(rows)]
                t=LongTable(cells,colWidths=widths,repeatRows=1,hAlign='LEFT',splitByRow=1,splitInRow=1)
                t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#164c60')),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f0f5f7')]),('LINEBELOW',(0,0),(-1,0),.5,colors.HexColor('#164c60')),('GRID',(0,1),(-1,-1),.2,colors.HexColor('#d5e0e5')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]))
                items+=[t,Spacer(1,7)];continue
            p=[line];i+=1
            while i<len(lines) and lines[i].strip() and not lines[i].startswith(('#','|','```','[[FIGURE:')):p.append(lines[i]);i+=1
            items.append(para(' '.join(p)))
        return items
    for idx,(name,title,content) in enumerate(DOCS):
        if idx:story.append(PageBreak())
        story.extend(render(content))
    doc.multiBuild(story)
    print('Created',OUT/'MediFlow_Complete_Project_Report.pdf')

def verify():
    import fitz
    document=fitz.open(OUT/'MediFlow_Complete_Project_Report.pdf')
    alltext='\n'.join(p.get_text() for p in document)
    missing=[title for _,title,_ in DOCS if title not in alltext]
    changed=[]
    for x in INV['python']+INV['frontend']:
        if hashlib.sha256((ROOT/x['path']).read_bytes()).hexdigest()!=x['sha256']:changed.append(x['path'])
    sampled={0,1,2,3,len(document)-1}
    for i,p in enumerate(document):
        text=p.get_text()
        if any(t in text for t in ['Complete technology stack','Table: invoices','GET /api/v1/appointments','Grounded AI draft and human review sequence','Architecture and workflow diagrams']):sampled.add(i)
    sampled=sorted(sampled)[:16]
    for i in sampled:document[i].get_pixmap(matrix=fitz.Matrix(1.2,1.2)).save(OUT/f'qa/page-{i+1:03d}.png')
    suspicious=[]
    for i,p in enumerate(document):
        for b in p.get_text('blocks'):
            if b[0]<30 or b[2]>p.rect.width-28 or b[1]<8 or b[3]>p.rect.height-8:suspicious.append({'page':i+1,'bbox':list(b[:4]),'text':b[4][:100]})
    result={'pages':len(document),'bytes':(OUT/'MediFlow_Complete_Project_Report.pdf').stat().st_size,'documents':len(DOCS),'viva_questions':len(QA),'diagram_definitions':len(DIAGRAMS),'missing_section_titles':missing,'application_source_hash_changes':changed,'out_of_page_text_blocks':suspicious,'rendered_pages':[x+1 for x in sampled],'characters_extracted':len(alltext)}
    (OUT/'evidence/document-quality-check.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (OUT/'qa/extracted-text.txt').write_text(alltext,encoding='utf-8')
    print(json.dumps(result,indent=2))
    if missing or changed or suspicious:raise RuntimeError('Review document-quality-check.json')

if __name__=='__main__':
    main_narrative();technology();architecture();ai();database();apis();modules();workflows();security_testing();status_future();academic_viva();diagrams();evidence();master();pdf();verify()
