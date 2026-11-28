# Backend architecture

## Layer responsibilities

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

| Package | Files | Responsibility |
| --- | --- | --- |
| __init__.py | 1 | Application entry/support module |
| api | 27 | HTTP endpoints, helpers and router composition |
| core | 11 | Settings, middleware, bounds, traffic, errors and logs |
| db | 6 | Engine, sessions, migration and safety checks |
| dependencies | 7 | FastAPI injection and authorization |
| evaluation | 60 | Offline/live evaluation, durable reporting and regression gates |
| llm | 15 | Provider adapter, prompts, parsing, schemas and grounding |
| main.py | 1 | Application entry/support module |
| mcp | 13 | Read-only capability-scoped tool runtime |
| models | 23 | ORM entities and domain enums |
| orchestration | 8 | Graph state, services, runtime and review nodes |
| provision_admin.py | 1 | Application entry/support module |
| rag | 21 | Ingestion, embeddings, hybrid retrieval and search adapters |
| repositories | 22 | Relational query and persistence layer |
| schemas | 25 | Validation and public DTO contracts |
| security | 3 | Password hashing and token handling |
| services | 39 | Application use cases |
| usage_controls.py | 1 | Application entry/support module |
| workflow_actions | 7 | Explicit action approval, identity and dispatch |

## Security and failure boundaries

Missing credentials select `UnconfiguredLlmClient` outside tests and fail explicitly; tests select `FakeLlmClient`. The real HTTP client maps transport/timeouts/status/refusal/truncation into typed errors. Domain failures should not be mistaken for transport failure: explicit workflow actions can return HTTP 200 with an execution status of `failed`. The complete route inventory captures declared responses; custom exception behavior is listed in the security section.
