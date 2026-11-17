# Infrastructure port ownership (Stage 1, R4)

Date: 17 November 2026, 11:35–12:15 IST. Host: Windows 10.0.26300, Docker Desktop engine 29.8.0 (context `desktop-linux`).

Every fact below came from read-only commands: `docker ps`, `docker inspect`, `docker volume ls`, `docker compose ps`, `docker compose config --hash`, `Get-NetTCPConnection`, `Win32_Process`, `sc qc`, HTTP `GET` against Qdrant and Elasticsearch, and `psql` inside each container with `default_transaction_read_only=on`. No container, volume, network or service was created, started, stopped, or reconfigured. The only process stopped was the previous audit session's own `next dev` server on port 3000, with the user's approval.

## Summary

| Role | Host port | Owner (verified) | Evidence of identity |
|---|---|---|---|
| Qdrant | 6333 HTTP, 6334 gRPC | Container `mediflow-qdrant` (`d042f6e7ff25`), Compose project `mediflow`, service `qdrant` | `GET /` reports 1.19.1, commit `6ab21cac`. The three collections the API lists are exactly the three directories in the container's `/qdrant/storage/collections` |
| Elasticsearch | 9200 | Container `mediflow-elasticsearch` (`d1fe2cc5dc1b`), Compose project `mediflow`, service `elasticsearch` | `GET /` returns node name `d1fe2cc5dc1b`, which is the container ID and hostname |
| **Protected PostgreSQL (legacy Phase 12 evidence)** | **127.0.0.1:5543** | Container `mediflow-phase12-test-pg` (`09b1cf95179a`), not Compose-managed | System identifier `7693454037125210146`. Labels `com.mediflow.phase=12`, `com.mediflow.purpose=isolated-test` |
| **Active development PostgreSQL** | **127.0.0.1:5545** | Container `mediflow-recovery-20261102` (`3f4ff6b5453a`), not Compose-managed | System identifier `7703449829303410722`, database `mediflow_recovery`. It is the `DATABASE_URL` in `backend/.env` |
| Test PostgreSQL | none designated | — | No container is both safe and referenced by test configuration. `backend/.env.test` points at 5543, which is protected |
| Native PostgreSQL 17 | 127.0.0.1:5432 and [::1]:5432 | Windows service `postgresql-x64-17` (`postgres.exe` PID 11640, parent `pg_ctl.exe` PID 8932), not Docker | Its own log recorded this session's probe connections from `127.0.0.1/32` and `::1/128` |

## Finding: port 5432 is shadowed by a native Windows PostgreSQL 17

The Compose `db` service (`mediflow-postgres`) publishes `0.0.0.0:5432` and `[::]:5432`. A native Windows service, `postgresql-x64-17`, also listens on `0.0.0.0:5432`. Data directory: `C:\Program Files\PostgreSQL\17\data`. Account: `NT AUTHORITY\NetworkService`. Start type: automatic.

A read-only probe connected to `127.0.0.1:5432`, `::1:5432` and `localhost:5432`, using the public placeholder credentials from `.env.example`. All three were rejected. At 11:42:05 IST, the PostgreSQL 17 log recorded `Role "mediflow" does not exist` for each attempt, matching `pg_hba.conf` lines 115 (`127.0.0.1/32`) and 117 (`::1/128`). The Compose container's log shows no such attempt.

Consequence: from this host, every `localhost:5432` default reaches PostgreSQL 17, not the Compose database. That includes `Settings.database_url`, `.env.example`, `backend/.env.example`, `backend/.env.test.example`, and the `tests/conftest.py` fallback. The Compose database itself is reachable only through `docker exec`. Today this fails closed, because PostgreSQL 17 has no `mediflow` role. It would stop failing closed if someone created that role on the native server.

## PostgreSQL inventory

All containers use PostgreSQL 16.15. "Public tables" counts `pg_tables` in schema `public`. "Alembic" is `public.alembic_version`. Head is `5a1f8c3b7d29`.

| Host bind | Container | Created | Volume | Database / role | Public tables | Alembic | System identifier | Purpose label | Restart | Repo dependents |
|---|---|---|---|---|---:|---|---|---|---|---|
| 5432 (shadowed) | `mediflow-postgres` (Compose `db`) | 2026-09-26 | `mediflow_mediflow_postgres_data` | `mediflow` / `mediflow`. Also holds `mediflow_test` | 17 | `f3b7c1a84e20` (behind head) | 7685836638230392866 | — | unless-stopped | None reachable from host |
| 0.0.0.0:5433 | `mediflow-test-pg` | 2026-10-05 | anonymous `1b5307186b9e…` | `mediflow_test` / `mediflow` | 4 | none | 7693063336487882786 | — | no | **None. Ownership unresolved** |
| 0.0.0.0:5434 | `mediflow-postgres-app` | 2026-09-29 | `mediflow_app_data` | `mediflow` / `mediflow` | 21 | `f2a3b4c5d62c` | 7690874562541154338 | — | no | **None. Ownership unresolved** |
| none (no network) | `mediflow-postgres-test` | 2026-09-26 | anonymous `d1e73e20e1d7…` | `mediflow_test` / `mediflow` | 4 | none | 7689930528407560226 | — | no | **None. Ownership unresolved. Unreachable from host** |
| **127.0.0.1:5543** | **`mediflow-phase12-test-pg`** | 2026-10-06 | `mediflow_phase12_test_data` | `mediflow_test` / `mediflow`. Also `mediflow_test_fixture`, `mediflow_test_full` | 5 (`alembic_version` + 4 checkpoint tables) | `5a1f8c3b7d29` | **7693454037125210146** | `isolated-test`, phase 12 | **no** | `backend/.env.test`, `phase12_e2e.storage.StorageConfig` |
| 127.0.0.1:5544 | `mediflow-demo-pg` | 2026-10-12 | anonymous `f12c32fc0be7…` | `mediflow_demo` / `mediflow_demo` | 27 | head | 7695672613468213283 | — | unless-stopped | Donor in `docs/mf45-backup-recovery-verification.md` |
| **127.0.0.1:5545** | **`mediflow-recovery-20261102`** | 2026-11-02 | `mediflow_recovery_20261102` | `mediflow_recovery` / `mediflow` | 27 | head | 7703449829303410722 | `synthetic-rebuild` | unless-stopped | **`backend/.env` `DATABASE_URL`**: API, Alembic, `GraphRuntime.create`, MCP |
| 127.0.0.1:5546 | `mediflow-backup-validation-20261102` | 2026-11-02 | `mediflow_backup_validation_20261102` | `mediflow_demo` / `mediflow_demo` | 27 | head | 7695672613468213283 (same as 5544) | `backup-validation` | no | `phase12_e2e/inspect_recovery_candidate.py` |
| 127.0.0.1:5547 | `mediflow-damaged-inspection-20261102` | 2026-11-02 | `mediflow_damaged_inspection_20261102` | role `mediflow`. Databases mirror 5543 | — | — | 7693454037125210146 (same as 5543) | `frozen-snapshot-inspection` | no | `phase12_e2e/restore_frozen_snapshot.py` |
| 127.0.0.1:5558 | `mediflow-mf04-faults-20261102` | 2026-11-02 | `mediflow_mf04_faults_20261102` | `mediflow_mf04_faults` / `mf04` | 27 | head | 7703462712674156578 | — | no | `workflow_recovery_tests` (hard allow-list) |
| 127.0.0.1:5560 | `mediflow-acceptance-20261102` | 2026-11-02 | `mediflow_acceptance_20261102` | `mediflow_acceptance` / `acceptance` | 23 (+4 checkpoint tables in `phase12_acceptance`) | head | 7703471251515228195 | `guarded-acceptance` | no | `phase12_e2e --isolated-acceptance` (identity-checked) |

Identity notes:

- 5546 has the same cluster system identifier as 5544, so it is a physical clone of `mediflow-demo-pg`. That matches the MF-45 document.
- 5547 has the same system identifier as 5543, so it is a physical copy of the protected cluster. Treat it with the same care.
- 5543 has restart policy `no`. After a Docker Desktop restart it will not come back by itself.
- The two "PostgreSQL instances" named in the roadmap are 5543 (protected legacy) and 5545 (active development). Their system identifiers differ, so they are different clusters, not two ports on one server.

## Search services

| Service | Container | Image | Host listeners | Volume | Contents (read-only) | Dependents |
|---|---|---|---|---|---|---|
| Qdrant | `mediflow-qdrant` | `qdrant/qdrant:v1.19.1` | `com.docker.backend` PID 20388 on `::`, `wslrelay` PID 30664 on `::1`, ports 6333–6334 | `mediflow_mediflow_qdrant_data` → `/qdrant/storage` | Collections `mediflow_demo_knowledge`, `mediflow_knowledge`, `mediflow_test_8f8db68e892c4efb90638adefd913317` | `RagRuntime` via `QDRANT_URL` (default `http://localhost:6333`), collection `mediflow_demo_knowledge` from `backend/.env` |
| Elasticsearch | `mediflow-elasticsearch` | `elasticsearch:8.19.3` | Same Docker relay pair, port 9200 | `mediflow_mediflow_elasticsearch_data` → `/usr/share/elasticsearch/data` | `mediflow_knowledge` 43 docs, `mediflow_demo_knowledge` 43 docs, test index 0 docs, all yellow. Security disabled | `RagRuntime`, index `mediflow_demo_knowledge` from `backend/.env` |

No native process holds 6333, 6334, or 9200.

## Other listeners seen

| Port | Owner | State at end of Stage 1 |
|---|---|---|
| 9000 | `mediflow-sonarqube` (Compose `sonarqube`) | Running, unchanged |
| 3000 | At baseline: the previous audit session's `next dev` (PIDs 30444 and 31496). Stopped with approval. This session's own `next start` was stopped after the browser check | Free |
| 8000 | Nothing. The API was not started | Closed |

## Networks and volumes

Networks: `mediflow_default` (Compose services), `mediflow_phase12_test_net` (5543 only), and the default `bridge` (all other standalone containers).

Volumes: 18 in total. 12 are named. 5 anonymous volumes are attached to containers, as listed above, plus `a14022c9…` and `b76ae6e1…` for SonarQube logs and temp. One anonymous volume, `9b2b7b330607…` (created 2026-09-30), is dangling and attached to nothing. It was left in place. Do not prune volumes until it is identified.

## Compose safety analysis (R4.3)

`docker compose ps` shows only the four Compose services. `docker compose config --hash '*'` renders the file without creating anything. Its hashes equal the `com.docker.compose.config-hash` label on each running container:

| Service | Hash (file = running) |
|---|---|
| db | `3707b9c08ce6…` |
| qdrant | `c84bf4457d89…` |
| elasticsearch | `f0a24301898b…` |
| sonarqube | `d4d8213030eb…` |

What that means for each Compose command:

| Command | Effect with today's file and no environment overrides |
|---|---|
| `docker compose up -d` | No-op. Hashes match, so no container is recreated. It cannot duplicate 5543, 5545, or the other standalone containers, because they carry no Compose labels |
| `docker compose up -d` with `POSTGRES_PORT`, `QDRANT_PORT`, `ELASTICSEARCH_PORT`, `POSTGRES_*`, or `ELASTICSEARCH_JAVA_OPTS` set in the shell or a root `.env` | Changes the hash and **recreates** the affected container. Named volumes are reused, so data persists, but the service restarts |
| Editing a service in `docker-compose.yml` | Same as above, for that service |
| `docker compose down` | Stops and removes the four Compose containers. Volumes persist. Anything using Qdrant or Elasticsearch is interrupted |
| `docker compose down -v` | **Deletes** `mediflow_mediflow_*` volumes, including the 43-item Qdrant and Elasticsearch indexes. Never run this |
| `docker compose up --remove-orphans` | Does not affect the standalone containers, because they are not in project `mediflow` |

The volume name prefix is `mediflow_mediflow_*`, because Compose prefixes the declared `mediflow_*` names with the project name. A different project name (`-p` or a different directory name) would create a fresh, empty set of volumes and fail to bind 6333, 6334, 9200, and 9000.

## Safe startup procedure

1. Run `docker ps` and confirm the containers above are up. Do not use `docker compose up` to "make sure". It is a no-op today, but it becomes a recreate as soon as an override is present.
2. Qdrant and Elasticsearch are already running and healthy. Check them with `GET http://127.0.0.1:6333/readyz` and `GET http://127.0.0.1:9200/_cluster/health`.
3. To reach the Compose database, use `docker exec mediflow-postgres psql …`. A host-side `localhost:5432` reaches native PostgreSQL 17. To use it from the host, either remap with `POSTGRES_PORT` (a deliberate recreate) or stop the native service. Both are operator decisions.
4. If 5543 is down after a Docker restart, start it with `docker start mediflow-phase12-test-pg`. Never recreate it.
5. Do not start the API (`uvicorn app.main:app`) against 5545 or 5543. Startup runs `PostgresSaver.setup()`. On 5543 the new guard now refuses. Stage 2 R5 should use a disposable database.

## Unresolved

- `mediflow-test-pg` (5433), `mediflow-postgres-app` (5434) and `mediflow-postgres-test` (no port) have no Compose labels, no purpose label, and no reference anywhere in the repository. Their contents were inventoried read-only. Who created them, and whether they can be retired, is unresolved. They were left untouched.
- The contents of the dangling volume `9b2b7b330607…` are unknown.
- The native PostgreSQL 17 instance's databases were not inspected. No credentials are available, and none were sought.
