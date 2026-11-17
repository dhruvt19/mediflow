# Phase-12 schema-preserving verification lifecycle

## Isolated acceptance after the historical storage loss

The historical port-5543 database remains protected and stopped. Its strict
`StorageConfig` target rule is unchanged. The approved development database on
5545 is also excluded from acceptance tests.

An explicit isolated mode uses only the labelled container
`mediflow-acceptance-20261102`, volume `mediflow_acceptance_20261102`, and
`127.0.0.1:5560/mediflow_acceptance`. Admission checks the private manifest,
container/image identity, loopback binding, volume, database role and PostgreSQL
cluster identity. There is no general alternate-database override.

One-time setup refuses existing destinations:

```powershell
.venv/Scripts/python.exe -m phase12_e2e.acceptance_setup
```

Only setup may initialize that fresh database and `phase12_acceptance`
checkpoint namespace. It creates unrelated synthetic baseline records before
any suite captures its snapshot, including an immutable revision and audit
record. Credentials and cluster identity remain outside Git under
`%USERPROFILE%\.codex\mediflow-acceptance-20261102`.

For subsequent runs, start only that existing container, then run the suites
**sequentially**, with a fresh evidence directory for each invocation:

```powershell
docker start mediflow-acceptance-20261102
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite connected --evidence-dir ../audit/2026-11-02/acceptance/final-connected
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite security --evidence-dir ../audit/2026-11-02/acceptance/final-security
.venv/Scripts/python.exe -m phase12_e2e.run --isolated-acceptance --suite regression --evidence-dir ../audit/2026-11-02/acceptance/final-regression
docker stop mediflow-acceptance-20261102
```

Reuse the labelled database without resetting its history. Tests retain the
original schema, function bodies and every pre-existing row hash. Only
explicitly owned mutable records may be cleaned up; immutable generated history
and its required foreign-key parents remain. The regression adapter uses real
commits and scoped ownership rather than a legacy outer savepoint, so independent
checkpoint readers can verify MF-04's atomic request commits. It exports no
legacy schema lifecycle fixture. No `.env` or `.env.test` is edited.

All modes clear the provider key in their process, disable live evaluation and
use the existing fake model boundary. Real synchronous/asynchronous HTTPX
transports are limited to loopback; MockTransport and ASGI transports still work
for provider-adapter unit tests. This is a test-process guard, not a general
operating-system network sandbox. A separately scoped synthetic evaluation test
may opt in with an explicitly injected fake client; it cannot make a provider call.

Guard regressions can run without a database:

```powershell
.venv/Scripts/python.exe -m pytest --noconftest -p phase12_e2e.fixtures -p no:cacheprovider -q phase12_e2e/test_acceptance_guards.py
```

These results apply to this isolated acceptance target. They do not claim
recovery or acceptance of the historical damaged database, paid-provider
acceptance, browser UAT, deployment certification or a load test.

`--match` accepts a pytest `-k` expression for focused diagnostics. The runner
records it in `selection.json`; a filtered run is not full acceptance.
After the unfiltered `accepted-*` suites complete, run
`.venv/Scripts/python.exe -m phase12_e2e.summarize_acceptance` from `backend` to independently
verify exits, JUnit, complete selections and schema/original-row preservation.
The summarizer refuses unexpected skips, missing function-body evidence or
any filtered selection. Keep prior failed evidence instead of overwriting it.

## Historical runner (existing storage only)

Run from `backend` with the existing virtual environment:

```powershell
.venv/Scripts/python.exe -B -m phase12_e2e.run
```

The default runner selects lifecycle probes and existing pure orchestration
unit tests. It uses `--noconftest` and an explicit fixture plugin, so the legacy
`tests/conftest.py` schema creation/destruction and shared-transaction overrides
are never loaded. Normal pytest behavior for existing tests is unchanged.

## Existing storage only

The only allowed database is `127.0.0.1:5543/mediflow_test`. Application tables
must resolve in the already-migrated `public` schema at head `5a1f8c3b7d29`.
Checkpoint storage defaults to the existing `phase12_contract_full` namespace.
An explicit `--checkpoint-schema` can select another existing Phase-12 namespace;
validation rejects missing/shadowed tables and incomplete package migrations.

LangGraph checkpoint tables are package-owned, not Alembic-owned. Installed
`langgraph-checkpoint-postgres` 3.1.3 requires `checkpoint_migrations`,
`checkpoints`, `checkpoint_blobs`, and `checkpoint_writes`, with migration
versions 0 through 9. Normal production `GraphRuntime.create()` calls
`PostgresSaver.setup()` during startup. The supported saver constructor and
`from_conn_string()` factory do not initialize schema themselves.

The test-only connection URL uses libpq's `options` / `search_path` mechanism:
`public,phase12_contract_full`. The dedicated runtime builds the same production
`GraphFactory`, `GraphRuntime`, real records services, Hybrid RAG services, and
MCP services with a validated existing `PostgresSaver`, without calling setup.
The test-owned FastAPI application's lifespan provisions these resources;
production application code and production startup behavior are unchanged.
API dependencies use ordinary independently committed sessions. No authorization
or route dependency is overridden. Test-mode LLM factory selection is existing
application behavior; this lifecycle task makes zero completion calls.

Never call `setup()` with this search path: its first CREATE targets `public`.
The fixture guards reject `setup()`, `metadata.create_all()`, and
`metadata.drop_all()` before test bodies execute. Missing initialization is a
hard failure, never a reason to create storage automatically.

## Data ownership and retention

Use `phase12_records.track(table_name, returned_id)` immediately after successful
API/service creation. Track generated child/resource IDs too. For idempotent
requests use `track_idempotency_key(key, endpoint)` after the operation; use a
run-owned unique key. Ownership is explicit: cleanup never deletes all rows
that appeared since a snapshot. Pre-existing primary keys cannot be claimed.

The fixture deletes only registered mutable records, in reverse foreign-key
dependency order, inside its teardown transaction. Unregistered rows are never
deleted. Do not mutate pre-existing records or attach test children to existing
clinical records. Teardown compares original-row hashes and table/column/index/
constraint/trigger definitions, and fails if original data or schema changed.

Audit events are append-only and generated document revisions are immutable;
both MUST remain. Cleanup follows their actual foreign keys transitively and
retains the required users, linked ClinicalDocuments, encounters, and patients.
Unreferenced registered mutable records are removed. Existing history is never
deleted and no immutability trigger is bypassed. Use synthetic accounts with
unique run IDs and retain the resulting ID manifest for audit/recovery evidence.
Checkpoint history, including the real probe's new thread, remains; no checkpoint
rows are deleted. This permits later independent-session and process recovery.

The minimal checkpoint probe runs a one-node nonclinical `StateGraph` with the
real saver. It closes the writer connection before opening a separate reader,
then recovers the same thread, checkpoint identity, and state. It does not insert
checkpoint SQL, reconstruct graph state manually, invoke clinical nodes, or
claim process restart recovery.

Evidence defaults to `%TEMP%/mediflow-lifecycle-restoration-20261006` and includes
JUnit XML, checkpoint connection/identity evidence, and schema/row-hash snapshots.
Use `--evidence-dir` to choose another output directory. URLs, passwords, tokens,
and plaintext clinical payloads are not written to these reports.

## Connected synthetic application-path verification

```powershell
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite connected --evidence-dir "$env:TEMP/mediflow-connected-e2e-20261006"
```

This explicit suite executes one synthetic patient case with three separately
owned encounters/workflows: positive approval/action, bounded regeneration, and
terminal rejection. All three branches share only immutable setup records and
can execute independently. It includes focused existing orchestration,
regeneration-policy, and action unit tests. It does not run the full regression.

The graph uses a scripted `FakeLlmClient` at the existing external completion
boundary. It consumes actual authorized records and actual Hybrid RAG results;
the documentation request is checked for those input identifiers. Intake uses
the ordinary factory's Fake clients and the application's normal deterministic
fallback when that fake has no intake-prompt response. Completion calls are
counted, including intake fallback attempts, without persisting prompt content.
Live-provider executions remain zero.

The patient interview currently does not automatically create or link the
encounter IntakeRecord. The test completes the actual interview, then submits
its chief concern through the supported administrative encounter-intake API.
The graph consumes that persisted encounter-scoped record. This is an explicit
API transfer, not an automatic integration claim or direct database insertion.

Approval creates the ClinicalDocument through the workflow application service;
the test then submits and finalizes it through the real document endpoints.
The graph's existing mock action node is not used as proof of action execution:
the separate Workflow Action API creates exactly one real patient task, followed
by an identical-key/payload replay and a changed-payload rejection.

Expected negative requests compare database row hashes before/after to prove
absence of mutation. The documented regeneration-limit audit is the one allowed
new audit event for that rejection. Workflow checkpoint state is never manually
constructed or edited by the tests. Test-generated revisions and child resources
are tracked by explicit owned encounter/workflow identity for teardown, including
when a test assertion fails.

Evidence includes endpoint/status traces, safe IDs, real passage provenance and
rank scores, checkpoint identities, LLM call counts, audit metadata key names,
and schema/original-row invariants. Correlation is reported separately for HTTP,
workflow state, audit, and action; no propagation is inferred from response
headers. Existing patient-name audit metadata is disclosed separately from raw
clinical narrative and secret checks.

Actual process restart verification, live-provider evaluation, security sweep,
and full regression remain separate tasks.

## Security discovery

```powershell
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite security --evidence-dir "$env:TEMP/mediflow-security-20261006"
```

The security suite keeps confirmed vulnerabilities as failing assertions. It
does not waive them with xfail, alter production behavior, or remediate findings
before reporting discovery. Evidence stores statuses, safe identifiers, metadata
key names, and disclosure flags; access tokens and credential values are omitted.

The connected security context uses two synthetic patients, distinct assigned
doctors, real GraphFactory/PostgresSaver/Hybrid RAG, and FakeLlmClient. A second
database-only context covers the remaining REST surfaces, audit tampering, and
document concurrency without initializing graph infrastructure. Both reuse the
schema guards, ownership registry, and immutable-history retention lifecycle.
Run only that additional context with `--suite security --security-surface-only`.

Adversarial documentation tests inject untrusted intake, encounter metadata,
retrieval text, and source metadata at component input boundaries. They do not
modify the knowledge indexes or insert checkpoints. Delimiting data and blocking
deterministic side effects do not prove that a live provider resists injection.
The suite separately checks citation substitution, unsupported prose, malicious
model output, request bounds, and fail-closed production signing configuration.

Concurrency coverage includes duplicate actions and concurrent finalization.
It is not a load test or exhaustive race exploration. Production fixes, full
backend regression, live-provider safety, and deployment verification remain
separate work. Inspect the security findings and gate decision before proceeding.


## P0 remediation tranche 1

Public registration permits doctors and rejects administrator requests with
403 `permission_denied`. Administrators are provisioned by a trusted local
operator, using existing account persistence and password hashing:

```powershell
.venv/Scripts/python.exe -m app.provision_admin --email admin@example.com --full-name "Administrator"
```

This operator command uses the configured database, prompts for a password
without echo, assigns the role on the server, and performs no schema setup.
It is not a public HTTP bootstrap mechanism. The command was not run against
a production database. Synthetic fixture administrators use the same trusted
service and still authenticate through the real login endpoint.

Every HTTP idempotency caller supplies a mandatory, read-only authorization
callback. It executes before reservation and again after rollback on a key
collision, before cached data is fetched. Mutation state/version checks remain
inside the operation so successful retries preserve their original response.
Role-only callbacks are used where administrators have global resource access,
including file deletion, whose successful response must replay after deletion.
The cache key, endpoint scope, fingerprint and database schema are unchanged.

Focused unit regressions can run without database access:

```powershell
.venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider -q phase12_e2e/test_p0_unit.py
```

The security suite includes these probes plus the connected exploit regressions.
Its remaining P2/P3 failures are intentionally retained. Do not run the legacy
backend suite against the preserved database: its default conftest invokes
`create_all`/`drop_all`. Full regression uses the explicit schema-preserving adapter:

```powershell
.venv/Scripts/python.exe -m phase12_e2e.run --suite regression --evidence-dir "$env:TEMP/mediflow-p0-regression"
```

The adapter exports synthetic user/client fixtures without registering the
legacy schema fixture. It uses real, owned transactions and replaces runtime initialization with existing storage
and tracks synthetic inserts for PK-scoped cleanup, retaining immutable
revisions/summaries/decisions and their parents. The default legacy command is
not permitted by the Phase-12 safety contract.
