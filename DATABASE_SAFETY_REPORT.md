# Database safety report (Stage 1, R1)

Date: 17 November 2026.

## Operator note

**Port 5543 is protected.** It is the Phase 12 evidence database: container `mediflow-phase12-test-pg`, cluster system identifier `7693454037125210146`, database `mediflow_test`. Its `public` schema holds only `alembic_version` and the four LangGraph checkpoint tables. The schemas `phase12_contract_baseline`, `phase12_contract_focused` and `phase12_contract_full` hold the checkpoint evidence that later acceptance work compares against.

- Do not run plain `pytest` while `backend/.env.test` points at 5543. It now refuses with exit code 4 before collecting a single test.
- Do not run `alembic upgrade`/`downgrade` with a URL on 5543. `alembic/env.py` now refuses before an engine is created.
- Do not start the API, or call `GraphRuntime.create`, with `DATABASE_URL` on 5543. It now refuses before opening a connection pool.
- The only supported way to touch 5543 is `python -m phase12_e2e.run`. It validates the storage read-only, forbids `create_all`, `drop_all` and `PostgresSaver.setup()`, and checks schema and row invariants before and after.
- `mediflow-damaged-inspection-20261102` (5547) is a physical copy of the same cluster. Treat it with the same care. The guard blocks only port 5543.
- To run the database-backed legacy suite, point `TEST_DATABASE_URL` in `backend/.env.test` at a disposable database first. Note that `localhost:5432` reaches the native Windows PostgreSQL 17, not the Compose container (see `INFRASTRUCTURE_PORT_OWNERSHIP.md`). That is Stage 2 work (R5/R13). This stage did not change any `.env` file.

## How each component chose its database before this change

| Component | Source of URL | Effective target today | Operation | Risk before Stage 1 |
|---|---|---|---|---|
| `tests/conftest.py` | `load_dotenv(backend/.env.test, override=True)`, then `DATABASE_URL = TEST_DATABASE_URL` | 127.0.0.1:5543/mediflow_test | `Base.metadata.create_all`, then **`drop_all`** at session end. Also `GraphRuntime.create` → `PostgresSaver.setup()` | **Any plain `pytest` would run DDL on protected storage** (prior audit E-03) |
| `alembic/env.py` | `Settings.database_url` (env var, then `backend/.env`) | 127.0.0.1:5545/mediflow_recovery | Migrations | Any shell with `DATABASE_URL` on 5543 would migrate it |
| `app.main` lifespan → `GraphRuntime.create` | `Settings.database_url` | 5545 | `PostgresSaver.setup()` (checkpoint DDL) | Same |
| `tests/test_orchestration_durability.py`, `test_workflow_phase6.py`, `test_workflow_phase7.py` | `GraphRuntime.create(settings.database_url)` | 5543 under conftest | Checkpoint DDL | Same as conftest |
| `app.db.session` engine, `SessionLocal` | `Settings.database_url` | 5545 | Ordinary DML | Intentionally **not** guarded: `phase12_e2e` uses it on 5543 with PK-scoped cleanup |
| `phase12_e2e.storage.StorageConfig` | `.env.test` | 5543, exact allow-list | Read-only validation, invariant snapshot | Already safe. It replaces the URL query when routing, so a `?port=` override cannot leak through |
| `phase12_e2e`, `workflow_recovery_tests`, `rebuild_synthetic` | Private env files | 5560, 5558, 5545 | `alembic upgrade` via subprocess, `setup()` | Each has its own allow-list. None targets 5543 |

## The guard

`backend/app/db/safety.py`, about 150 lines, no new dependencies.

- `resolve_database_target(url, environ=None) -> DatabaseTarget` normalizes `postgresql+<driver>://` to `postgresql://` and parses with libpq's own parser (`psycopg.conninfo.conninfo_to_dict`). It applies libpq's fallbacks: `PGHOST`/`PGHOSTADDR`, `PGPORT`, `PGDATABASE`, and port 5432 for empty entries. It returns hosts, ports and database, never credentials.
- `ensure_unprotected_database(url, *, operation, environ=None)` raises `ProtectedDatabaseError` if any resolved port is in `PROTECTED_DATABASE_PORTS = frozenset({5543})`. It logs a structured `database.guard.refused` event and otherwise returns the target.
- `DatabaseTargetError` (a `ValueError`) covers a missing URL, a non-PostgreSQL scheme, unparseable input, a non-numeric port, and `service=`/`PGSERVICE`, whose port cannot be verified. `ProtectedDatabaseError` subclasses it.

Design decisions:

- **libpq parsing, not `sqlalchemy.make_url`.** libpq lets query parameters override the URL authority. `postgresql://u@127.0.0.1:5432/db?port=5543` connects to 5543. SQLAlchemy's psycopg dialect also copies query parameters into the connect arguments. `make_url(...).port` reports 5432 for that URL and `None` for `...@/db?host=127.0.0.1&port=5543`, so a naive check would allow both. This was confirmed during the session.
- **Port-based, any host.** Docker binds 5543 on loopback only, but `localhost`, `127.0.0.1`, `[::1]`, a socket directory, and a remote alias all reach the same listener. Blocking the port on any host is deliberately conservative.
- **No bypass switch.** Every approved use of 5543 goes through `phase12_e2e`, which never reaches these boundaries. An override environment variable would be exactly the "alternate configuration path" R1 asks to close.
- **Fail closed, without leaks.** libpq parse errors quote their input, which can include the password. The guard raises its own message `from None`, and the refusal message contains only `host:port/database`.
- **Offline Alembic (`--sql`) is not guarded.** It renders SQL without connecting.

Execution boundaries wired:

| Boundary | File | When it runs |
|---|---|---|
| Pytest session | `tests/conftest.py` `pytest_configure` → `pytest.UsageError` | Before collection, before any fixture. It is a hook rather than an import-time check, because `phase12_e2e.regression_fixtures` imports this module as a library on 5543 without registering its DDL fixtures |
| Pytest schema fixture | `tests/conftest.py` `_apply_schema`, immediately before `create_all` | Second layer, in case the module is reused as a plugin |
| Online migrations | `alembic/env.py` `run_migrations_online`, before `engine_from_config` | Checks the URL Alembic will actually use (`sqlalchemy.url`) |
| Checkpointer initialization | `app/orchestration/runtime.py` `GraphRuntime.create`, before `ConnectionPool` | Covers API startup, the conftest shared runtime, and the durability tests |

## Verification

All tests run with `--noconftest`, contact no database, and use fake credentials (`guard_probe_user` / `Pr0tected-Not-A-Real-Password`). Even if the guard regressed, no write could authenticate.

`tests/test_database_safety.py`, 28 tests, all passing:

- 8 protected URL forms are rejected: SQLAlchemy URL, plain URL, `postgres://` with `[::1]`, a remote host, query `?port=` over an authority port, query host and port with an empty authority, a multi-host list, and libpq keyword form. `PGPORT=5543` with no explicit port is also rejected.
- An explicit safe port overrides `PGPORT=5543` and is accepted.
- 5 safe targets are accepted with the correct description: 5545, 5560, 5433, `localhost` with the default port, and a socket-style URL with no host.
- Missing (`None`, empty, whitespace), unsupported scheme, unparseable, non-numeric port, `service=` and `PGSERVICE` all raise `DatabaseTargetError`. Messages contain neither the user nor the password, and the exception chain is suppressed.
- The refusal log record carries `event=database.guard.refused` and no credentials.
- `GraphRuntime.create` refuses before `ConnectionPool` is called (mock asserted not called). With a safe URL it still builds the pool and calls `setup()` once (mocks).
- **Reproduction of the documented legacy layout.** The real `conftest.py` is copied unchanged next to a `.env.test` containing `TEST_DATABASE_URL=…@127.0.0.1:5543/mediflow_test`, plus a test body that would fail if it ran. Plain `pytest` exits with code 4 (`USAGE_ERROR`), prints the refusal naming `127.0.0.1:5543/mediflow_test`, and never runs the test body.
- Real `alembic upgrade head`, run in a subprocess with `DATABASE_URL` on 5543 and `sqlalchemy.engine_from_config` replaced by a tripwire, exits non-zero with `ProtectedDatabaseError`. The tripwire never fires.

Against the real `backend/.env.test` (5543), run in this order:

1. `python -m pytest -p no:cacheprovider --collect-only -q tests/test_health.py` exited 4 with the refusal. `--collect-only` never runs fixtures, so this was safe even before the guard was proven.
2. `python -m pytest -p no:cacheprovider -q` (the exact plain command the audit warned about) exited 4 with the same refusal. No test was collected.

Legitimate paths still work:

- `phase12_e2e/test_acceptance_guards.py` with `-p phase12_e2e.fixtures`: 14 passed.
- `import tests.conftest` as a library, as the regression plugin does, succeeds, and the engine URL still resolves to 5543 for read-validated use.
- The full database-free backend selection: 1,312 passed. That is 1,284 pre-existing tests (identical to the prior audit) plus the 28 new ones.

## Port 5543 before and after

Read-only fingerprint: MD5 of all non-system relation names and kinds, plus `pg_stat_database` tuple counters.

| When | Catalog MD5 | Inserted | Updated | Deleted | Commits |
|---|---|---:|---:|---:|---:|
| 11:52 IST (before guard verification) | `15f767d049a7af34ea3f2bb042df3b9f` | 0 | 0 | 0 | 1293 |
| 12:07 IST (after all Stage 1 work) | `15f767d049a7af34ea3f2bb042df3b9f` | 0 | 0 | 0 | 1460 |

The catalog is unchanged and no tuple was written. The commit counter rose only because of this session's own read-only `SELECT` probes (`default_transaction_read_only=on`). `public` still holds the same 5 tables it held at baseline.

## Residual risks

- `backend/.env.test` still targets 5543. That is safe now, but the database-backed legacy suite cannot run until a disposable database is configured.
- `PROTECTED_DATABASE_PORTS` is a code constant. Protecting another port, for example 5547, means editing it and adding a test.
- The guard protects these four boundaries only. A hand-written `psql` or ad-hoc script can still connect to 5543. That is out of scope for code and is covered by the operator note above.
