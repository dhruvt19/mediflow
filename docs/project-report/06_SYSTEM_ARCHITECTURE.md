# System architecture and design

## High-level structure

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
