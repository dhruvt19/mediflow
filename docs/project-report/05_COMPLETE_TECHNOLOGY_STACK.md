# Complete technology stack

Versions below distinguish locally installed Python distributions from frontend lockfile versions and declared model identifiers. Installed does not mean every package is directly imported. Manifest ranges constrain compatibility; exact distribution versions describe this machine, not every deployment. Source paths establish integration; this report does not verify current external provider catalogs.

The primary tradeoff is a typed, service-based Python backend with a server-rendered React interface. SQLAlchemy keeps domain persistence explicit; LangGraph contributes resumable orchestration; local retrieval avoids using a hosted embedding API. Qdrant and Elasticsearch provide complementary retrieval signals but introduce two index lifecycles and failure dependencies. A cross-encoder can improve relevance ordering at additional inference cost; no measured gain is asserted here.

Frontend state uses React hooks and server components rather than an installed Redux/Zustand package. Forms use project components and validation logic rather than an identified form-framework dependency. No WebSocket subscription or browser real-time streaming implementation was established. Custom CSS provides styling; no Tailwind, shadcn, charting or browser upload-storage SDK is declared in the frontend manifest.

| Technology | Version / evidence | Category | Actual purpose | Location | Status |
| --- | --- | --- | --- | --- | --- |
| fastapi | 0.162.0 | API framework | Routes, dependency injection, OpenAPI | backend/app/main.py | Source usage verified |
| starlette | 1.3.1 | ASGI foundation | Request/response and middleware infrastructure | backend/app/core/middleware.py | Source usage verified |
| uvicorn | 0.54.0 | ASGI server | Runs the FastAPI application | backend/docker-entrypoint.sh | Source usage verified |
| sqlalchemy | 2.0.52 | ORM | Relational models, sessions, queries and locking | backend/app/models/; backend/app/repositories/ | Source usage verified |
| alembic | 1.13.3 | Migrations | Versioned relational schema | backend/alembic/ | Source usage verified |
| psycopg | 3.2.13 | PostgreSQL driver | Database access for ORM and checkpoint infrastructure | backend/app/db/session.py | Source usage verified |
| pydantic | 2.13.5 | Validation | Typed requests, output contracts and field validation | backend/app/schemas/; backend/app/llm/schemas.py | Source usage verified |
| pydantic-settings | 2.15.0 | Configuration | Environment-backed settings with validators | backend/app/core/config.py | Source usage verified |
| PyJWT | 2.15.1 | Authentication | Signs and validates access tokens | backend/app/security/jwt.py | Source usage verified |
| bcrypt | 4.3.0 | Password hashing | Hashes passwords and verifies supplied passwords | backend/app/security/password.py | Source usage verified |
| python-multipart | 0.0.32 | Request parsing | Form login and multipart upload parsing | backend/app/api/v1/endpoints/auth.py; patient_files.py | Source usage verified |
| httpx | 0.27.2 | HTTP transport | Compatible chat completion calls and test clients | backend/app/llm/client.py | Source usage verified |
| langgraph | 1.2.11 | Workflow orchestration | Typed graph, branching and review interrupt | backend/app/orchestration/graph.py | Source usage verified |
| langgraph-checkpoint-postgres | 3.1.3 | Workflow persistence | Durable graph checkpoints | backend/app/orchestration/runtime.py | Source usage verified |
| psycopg-pool | 3.2.8 | Connection management | Owns checkpoint connection pool | backend/app/orchestration/runtime.py | Source usage verified |
| qdrant-client | 1.19.1 | Vector search client | Semantic knowledge retrieval and ingestion | backend/app/rag/infrastructure/qdrant_repository.py | Source usage verified |
| elasticsearch | 8.19.3 | Lexical search client | BM25-style lexical branch and index administration | backend/app/rag/infrastructure/elasticsearch_repository.py | Source usage verified |
| sentence-transformers | 6.1.0 | Local model inference | Dense embedding and cross-encoder inference | backend/app/rag/embeddings.py; reranker.py | Source usage verified |
| mcp | 1.30.0 | Tool protocol | Read-only in-process capability interface | backend/app/mcp/server.py | Source usage verified |
| sse-starlette | 3.6.0 | Protocol transport dependency | Declared support for MCP ecosystem; no clinical SSE stream established | backend/pyproject.toml | Declared / indirect |
| pytest | 9.2.0 | Tests | Unit, integration and guard verification | backend/tests/; backend/phase12_e2e/ | Development / build |
| ruff | 0.5.7 | Static quality | Lint and formatting checks | backend/pyproject.toml | Development / build |
| pylint | 4.1.3 | Static analysis | Deeper static analysis and baseline tracking | backend/pyproject.toml; backend/pylint-baseline.json | Development / build |
| mypy | 2.4.1 | Type checking | Strict boundary types; configured file scope is limited | backend/pyproject.toml | Development / build |
| torch | 2.14.0 | Model runtime | Transitive inference runtime; not a custom training pipeline | backend/app/rag/embeddings.py; reranker.py | Declared / indirect |
| transformers | 5.17.0 | Model ecosystem | Transitive tokenizer/model loading; no custom fine-tuning verified | backend/app/rag/embeddings.py; reranker.py | Declared / indirect |
| pytest-cov | 5.0.0 | Test tooling | Declared coverage plugin; no fresh coverage percentage measured | backend/pyproject.toml | Development / build |
| python-dotenv | 1.2.3 | Development configuration | Environment-file support in development/test dependencies | backend/pyproject.toml; test configuration | Development / build |
| setuptools | 84.2.1 | Build tooling | Declared Python package build backend | backend/pyproject.toml | Development / build |
| lucide-react | 1.52.0 | Frontend | UI icons | frontend/package.json; imports in frontend/ | Source/lock verified |
| next | 16.4.6 | Frontend | App Router, SSR, pages and proxy routes | frontend/package.json; imports in frontend/ | Source/lock verified |
| react | 19.2.8 | Frontend | Component rendering and hooks | frontend/package.json; imports in frontend/ | Source/lock verified |
| react-dom | 19.2.8 | Frontend | Browser rendering | frontend/package.json; imports in frontend/ | Source/lock verified |
| server-only | 0.0.1 | Frontend | Protect server-only modules | frontend/package.json; imports in frontend/ | Source/lock verified |
| @testing-library/jest-dom | 7.0.1 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @testing-library/react | 16.3.3 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @testing-library/user-event | 14.6.7 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @types/node | 22.20.1 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @types/react | 19.2.18 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @types/react-dom | 19.2.6 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| @vitejs/plugin-react | 6.1.1 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| eslint | 9.39.5 | Frontend tooling | Linting | frontend/package.json; imports in frontend/ | Source/lock verified |
| eslint-config-next | 16.4.6 | Frontend tooling | Typed component/test/build support | frontend/package.json; imports in frontend/ | Source/lock verified |
| jsdom | 29.1.1 | Frontend tooling | DOM test environment | frontend/package.json; imports in frontend/ | Source/lock verified |
| typescript | 5.9.3 | Frontend tooling | Static typing | frontend/package.json; imports in frontend/ | Source/lock verified |
| vitest | 5.0.5 | Frontend tooling | Unit/component tests | frontend/package.json; imports in frontend/ | Source/lock verified |
| Python | >=3.11; local 3.12 | Language | Backend, migrations, tests and operator scripts | backend/pyproject.toml | Active |
| TypeScript / TSX | Manifest ^5.7.2; lock above | Language | Typed frontend code | frontend/app/; components/; lib/ | Active |
| CSS | No version | Styling | Project-defined global/component classes | frontend/app/globals.css | Active; no Tailwind dependency |
| SQL / PostgreSQL | See Compose image declaration | Relational store | Transactional operational data and graph checkpoints | docker-compose.yml; compose.stage4.yml | Configured; not connected here |
| SQLite | Python standard-library runtime | Local admission store | Single-host persistent traffic accounting | backend/app/core/traffic.py | Active configuration |
| BAAI/bge-small-en-v1.5 | Configured model identifier | Embedding model | 384-dimensional semantic vectors | backend/app/core/config.py; rag/embeddings.py | Configured; real inference not rerun |
| cross-encoder/ms-marco-MiniLM-L-6-v2 | Configured model identifier | Reranker | Rescore candidate passages | backend/app/core/config.py; rag/reranker.py | Configured; not rerun |
| Gemini-compatible endpoint | Configured default: gemini-3.8-flash | Hosted LLM | OpenAI-compatible chat-completions protocol | backend/app/core/config.py; llm/client.py | Default string only; availability not verified |
| Groq / OpenCode routing | Configuration-dependent | Provider variants | Output-format/routing adapters and historical benchmarks | backend/app/llm/output_contract.py; client.py | Conditional source paths |
| Docker / Compose | Definition present; engine not queried | Containers | Application images and isolated/local infrastructure | backend/Dockerfile; frontend/Dockerfile; compose.stage4.yml | Configured; not started here |
| Git / GitHub Actions | Commit recorded in evidence | Version control / CI | Source history and quality/release gates | .github/workflows/ | Configured; hosted state not queried |
| SonarQube | See source Compose image | Static analysis | Local scan service and PowerShell launcher | sonar-project.properties; run-sonar-scan.ps1 | Configured; not run |
| PowerShell / POSIX shell | Host-dependent | Operations | Windows scan and container entrypoint scripts | run-sonar-scan.ps1; backend/docker-entrypoint.sh | Active scripts |
| actionlint / Trivy | See locked tool installer | Quality/security tooling | Locked installation, workflow and secret/image checks | scripts/install_locked_tools.py; .github/workflows/ | Configured; no new vulnerability audit |
| JSON / YAML / TOML / Markdown | Format specifications | Data and configuration | Contracts, datasets, corpus, workflows, dependency declarations | backend/data/; manifests; docs/ | Active |

## Image declarations: docker-compose.yml

```text
3: image: postgres:16-alpine
21: image: qdrant/qdrant:v1.19.1
38: image: docker.elastic.co/elasticsearch/elasticsearch:8.19.3
68: image: sonarqube:community
```

## Image declarations: compose.stage4.yml

```text
5: image: postgres:16-alpine
19: image: postgres:16-alpine
33: image: docker.elastic.co/elasticsearch/elasticsearch:8.19.3
51: image: qdrant/qdrant:v1.19.1
59: image: mediflow-api:stage4-verified
88: image: mediflow-frontend:stage4-verified
```

## Image declarations: backend/Dockerfile

```text
1: FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS build
22: FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
```

## Image declarations: frontend/Dockerfile

```text
1: FROM node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee AS build
10: FROM node:22-bookworm-slim@sha256:e9f565d32859f0cbfb52125eafe8be39390f24dac302dc3cdf566e8ba3ab21ee
```
