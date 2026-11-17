# MF-04 workflow transaction recovery

Date: 2 November 2026. The workflow checkpoint/application transaction split is
fixed for requests using the updated service. No schema migration is needed.
The protected database and approved development database were not used for
fault injection.

## Cause and implementation

The process runtime formerly used an autocommit checkpoint pool. Start, resume
and document-link checkpoints could therefore survive a failed SQL transaction
that lost its revision, document, audit events and idempotent replay response.
Retrying then encountered an already-started or already-completed workflow.

`GraphRuntime.for_session()` supplies a request-bound view. Each graph
operation resolves the SQLAlchemy session's current psycopg connection and
constructs the library's supported connection-backed PostgresSaver. It does
not use a cached driver connection across rollback or commit. A graph copy
retains the existing nodes/services and changes only its checkpointer; the
process runtime remains shared infrastructure.

The request owner, IdempotencyService, commits checkpoints, revisions, clinical
documents, audit events and replay responses together. A failure before commit
rolls all of them back. A commit followed by a lost response leaves a durable
replay, which is returned without repeating the operation. A session-bound
runtime never initializes storage or closes the borrowed pool/session.

A physical transaction is established before the saver can enter its
non-pipeline transaction fallback. That fallback must release a savepoint,
never commit the request transaction. Both modes have real PostgreSQL coverage.
See [Psycopg transaction behavior](https://www.psycopg.org/psycopg3/docs/basic/transactions.html).
The installed PostgresSaver 3.1.3 source was inspected to verify its direct
connection constructor, cursor locking, pipeline and fallback behavior.

Regeneration also checkpoints the new draft, review feedback, revision identity
and attempt number in the same transaction as its revision and audit events.
LangGraph state updates replace the interrupted task. The runtime re-enters
only the pure human-review node when needed to persist the review interrupt
again; it does not regenerate or consume the clinician's decision. Approval
then uses the latest reviewed revision and links the same document in SQL and
checkpoint state.

Historical compensating reads now acquire the workflow advisory lock before
checking/creating missing records. Concurrent reads cannot create two repair
documents. The initial draft audit now records its actual revision identity.

## Review-round contract and compatibility

The resume API accepts `expected_regeneration_attempt`, a nonnegative integer
that identifies the draft the clinician reviewed. The frontend sends its
displayed attempt for approve, reject and regenerate. The backend checks it
under the workflow lock. A request for an older round fails with the existing
409 concurrent-modification error even if it has a fresh idempotency key.

An omitted field defaults to round zero. Legacy clients can perform an initial
review and replay a previously cached request. To review later regenerated
drafts they must send the current attempt; the server will not silently target
the newest draft. Direct service callers can supply the same argument and must
own their commit/rollback and retry identity explicitly.

For legacy payloads that omit this field, fingerprint serialization excludes
only the new field. Existing stored request fingerprints are preserved. An
explicit round is included in new fingerprints. Reusing a key with a changed
payload still fails. Authorization is checked before replay, including after
the uniqueness collision rolls the request session back.

This change prevents new partial commits. It cannot recreate an unknown
historical request payload, original response or missing audit history from
old independently committed checkpoints. Existing compensating reads can
repair supported missing revision/document cases, but do not fabricate the
lost original review audit. Ambiguous historical replay must remain a conflict
and needs reviewed reconciliation. The protected database's missing records
remain the separate MF-45 limitation.

## Verification

The dedicated, labelled PostgreSQL 16 target is port 5558. Real migrations and
checkpoint setup ran only there. All test-created immutable rows are retained.
See `backend/workflow_recovery_tests/README.md` for guarded reproduction.

The PostgreSQL suite verifies start, approve, reject and regenerate across:

- Failures after checkpoint work and within a partially written checkpoint.
- Audit and replay-response storage failures using actual SQL errors.
- Failure before commit, and termination of the request's PostgreSQL connection.
- Lost acknowledgement after an actual commit, followed by exact saved replay.
- Concurrent retries with the same key and competing keys for the same round.
- Stale rounds, legacy request fingerprints and current authorization on replay.
- Independent-connection visibility before commit and process restart reads.
- Non-pipeline saver fallback, retained review interrupts, and latest-draft
  content/revision/document consistency after two regenerations.
- A reproduced legacy split and concurrent compensating reads that create and
  link only one document.

The main PostgreSQL suite passed **38 tests**. One additional targeted
PostgreSQL test passed for the independent regeneration-limit refusal audit
(39 distinct PostgreSQL tests total; `mf04-limit.log` / `mf04-limit.xml`).
Final counts and command results are recorded in implementation-progress.md and
the evidence logs. The broader isolated selection passed 533 tests; a focused
39-test rerun passed after the final read-reconciliation lock change. The full
frontend suite passed 133 tests. Lint, type checking and production build are
checked separately. No assertions or protected-database guards were weakened.
Ruff lint/format and Pylint's error checks passed on the changed production code.

Initial verification caught and corrected the lost review interrupt and a
test-double transaction mismatch. One exploratory selection of the existing
database-backed correlation module produced 11 fixture errors under
`--noconftest`; it is not counted as passing or as connected verification.
That legacy fixture environment remains separate from these guarded tests.

## Limits

The guarantee covers committed database effects and keyed replay. An inference
call may repeat after a rollback: its provider-side execution cannot participate
in PostgreSQL commit. No exactly-once provider billing or external action
guarantee is claimed. Tests used deterministic agents and made no paid calls.

Transactions and their workflow lock remain open during synchronous graph
execution. Deployment-specific timeouts, load behavior and provider latency
acceptance were not tested here. The implementation requires the configured
PostgreSQL/psycopg stack; an autocommit driver is rejected for workflow writes.
No distributed-database transaction is introduced. This is bounded regression
evidence, not a production-readiness certification.
