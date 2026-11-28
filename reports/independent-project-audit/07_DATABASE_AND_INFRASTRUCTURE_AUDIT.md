# 07 — Database and Infrastructure Audit

## 1. Schema and migrations

* PostgreSQL 16, 27 public tables after migration (domain, audit, idempotency, document revisions, intake sessions, summaries, proposals, decisions, workflow actions, files, billing, LangGraph checkpoints).
* Alembic: 19 linear revisions, single head; `upgrade head` 4 s; `alembic check` — no drift between ORM and migrated schema; `downgrade base` and re-upgrade succeed (executed on the disposable audit DB).
* Static diff (reviewer): one CHECK constraint exists only in a migration; double-prefixed constraint names; autogenerate would try to drop LangGraph checkpoint tables if run carelessly (they are excluded from metadata).
* **27 foreign keys without a supporting index** (measured via `pg_constraint`/`pg_index`), e.g. `audit_events.actor_id` (AUD-039).
* Constraints that matter work: appointment overlap `EXCLUDE` (409 verified), idempotency `UNIQUE` (verified), audit append-only trigger (UPDATE/DELETE blocked — verified; **TRUNCATE succeeded** as the app role — AUD-039).

## 2. Data integrity — verified operations

| Operation | Result |
|---|---|
| Create/read/update/search (patients, encounters, intake, documents, appointments, invoices, files) | PASS (09) |
| Transactions: mutation + audit atomic; rollback on failure | PASS (lifecycle suite 23/23; legacy suites) |
| Persistence after DB restart (named volume) | PASS — identical counts |
| Checkpoint persistence across DB + API restart | PASS |
| Concurrency: idempotent replay | PASS |
| Concurrency: void vs payment | **FAIL** — 1 payment row on a VOID invoice (AUD-012) |
| Referential validation | **FAIL** — foreign encounter accepted, nonexistent → 500 (AUD-013) |
| Unsafe SQL | None found; parameterised throughout; SQLi probe inert |
| N+1 queries | patient history and frontend name lookups (AUD-044) |

## 3. Access control and privilege

The application connects as the schema owner (in the audit stack the bootstrap superuser; in compose stacks the owning role). No separate migration/runtime roles, no row-level security, startup requires DDL for checkpoint setup (AUD-047). Tenant isolation: single-tenant design; per-doctor scoping is implemented in services (not in the database).

## 4. Retention, backup and recovery

* No retention/purge jobs (idempotency responses with PHI retained indefinitely — AUD-040; PHI copied into immutable audit metadata — AUD-050).
* Backup/restore: documented procedures and prior evidence of restore drills (`docs/mf45-*`), but **no automated daily backups or WAL archiving** (NFR-013/014 not implemented).
* The repository's own history records a damaged legacy development database (quarantined, root cause unestablished — Stage 2 report §10), which underlines the absence of automated PITR.

## 5. Search and vector stores

| Store | Security | Persistence | Consistency |
|---|---|---|---|
| Elasticsearch 8.19.3 | xpack security on; separate query (read) and ingestion (write/manage) users — verified | developer compose: named volume; tests: tmpfs; no snapshot policy | written by the same ingestion run as Qdrant; no transactional coupling; stale versions not retired (AUD-021) |
| Qdrant 1.19.1 | API key + JWT RBAC (`r` vs `rw` tokens) — verified | same as above | same |

Synchronisation relational ↔ vector/search: not applicable for patient data (patient records are never indexed); knowledge corpus is versioned by front-matter but ingestion does not swap atomically.

## 6. Infrastructure (Docker / Compose)

* `backend/Dockerfile`: multi-stage, digest-pinned `python:3.12-slim`, wheel-only installs with constraint files, non-root uid 10001, provenance reports, healthcheck on `/api/v1/ready` (which wedges under AUD-004). Migrations are a separate command (good).
* `frontend/Dockerfile`: Node build → distroless `cc-debian13:nonroot` with patched libc and provenance; healthcheck on `/login`.
* `docker-compose.yml`: developer services with fixed ports and `secrets/*.env`; `compose.stage4.yml`: disposable verified stack with generated secrets and loopback ports. Neither is a production deployment.
* Image vulnerability state (prior hosted evidence, not re-run): 108 HIGH, 0 CRITICAL accepted until 2026-12-22 for engineering only (AUD-036).

## 7. Scores

Database: I 90 · E 88 · P 55. Vector DB: 90/90/50. Search: 90/90/50.
