# MF-45 storage diagnosis and proposed recovery

Follow-up: see `mf45-backup-recovery-verification.md` for the completed cold
snapshot, isolated validation, rejected demo candidate, confirmed lack of an
external backup, and subsequent user-approved clean environment activation.
The diagnosis below is retained as the earlier record.

Date: 2 November 2026. Status: diagnosis complete; data recovery blocked on a
verified backup and an approved recovery path. No database repair performed.

## Confirmed target and extent

- Container: `mediflow-phase12-test-pg`, created 6 October 2026.
- Volume: `mediflow_phase12_test_data`, created 6 October 2026. Container and
  volume labels identify Phase 12 and the same isolated-test task.
- Mapping: loopback `127.0.0.1:5543` to container port 5432; volume mounted at
  `/var/lib/postgresql/data`.
- Database: `mediflow_test`, PostgreSQL 16.15, Alembic marker `5a1f8c3b7d29`.
- All **22 application tables** in current ORM metadata are absent, not just
  `idempotency_keys`. No alternate schema contains the application tables.
- Migration markers and checkpoint tables remain. `phase12_contract_full`
  contains 12,224 checkpoints, 7,384 blobs and 51,933 writes at inspection.
- WAL configuration: `archive_mode=off`, `wal_level=replica`, no archive command
  configured. No continuous-archive restore path was established. This does not
  exclude an external volume/VM backup; retained WAL alone is not a verified
  recovery plan.

This is the intended target according to its identity, mount, labels and
documented runner. A recoverable authoritative copy of the missing application
data has **not** been identified.

## Schema history and backup investigation

Migration `b3037e7178dc` creates the idempotency table with its primary key and
unique `(idempotency_key, endpoint)` constraint. Later migrations lead to the
current head. The head marker is not evidence that these tables still exist.

Three historical observability manifests, under `connected`, `connected-final`
and `regression`, show all 22 public application tables before and after their
recorded runs. The evidence summary retains source hashes, table names and
row-hash counts without copying clinical payloads.

These manifests contain definitions and row checksums, **not restorable row
contents**. They are not backups. Surviving LangGraph checkpoints are also not
a complete authoritative replacement for users, payments, audit and clinical
records. Do not reconstruct those tables from model output/checkpoints.

No logical SQL/dump/backup artifact was found in the inspected repository or
top-level Downloads files. Other Docker volumes/containers exist; they are
not presumed authoritative, started, attached, or modified. The ignored local
`backend/.pgdata` belongs to PostgreSQL **17**, predates the October Phase-12
volume, and is not mounted by this container. Do not mount it into PostgreSQL 16.
Backup discovery is bounded: this does not exclude backups on other disks,
external services, Windows/VM snapshots or locations the operator has not named.

The pattern is consistent with removal of ORM-managed tables while leaving
Alembic/checkpoint tables, such as the legacy test fixture's `drop_all` path.
This is a **hypothesis**, not an attributed or proven deletion event. No
statement/audit history establishing the actual deletion was found here.

## Proposed recovery plan for review

1. Preserve this volume and retained checkpoint history. Before any approved
   repair, make a protected backup/snapshot of the surviving state and verify it
   is readable. Do not write raw checkpoints or credentials into Git/reports.
2. Obtain the operator's backup catalog/location and verify creation time,
   PostgreSQL major version, database identity and provenance. Identify whether
   SQL records and checkpoints represent a compatible recovery point.
3. Restore a candidate into a **new isolated volume/database**, with separate
   ports and restricted credentials. Never overwrite the current volume during
   discovery. Assess schema, constraints, immutability triggers, entity/foreign
   key integrity and original-row counts/hashes against historical evidence.
4. Test workflow/document/audit relationships and idempotency records, especially
   incomplete reservations. Do not delete or replay reservations automatically.
   Test replay, authorization, payment balance and regeneration with synthetic
   owned records in the restored copy, not the preserved original.
5. Present verification and rollback evidence for approval of any switch or
   in-place repair. Run the schema-preserving preflight before integrated tests.
   Restoring only an empty idempotency table cannot satisfy acceptance.

If no recoverable backup exists, the alternative is an explicitly approved
**new synthetic environment**, built from migrations on a new empty database.
That is a rebuild with missing historical data, not recovery. Retain the
original volume for future investigation and make the data-loss decision explicit.

## Evidence and commands

From `backend`, read-only and without startup/migration/test-schema setup:

```powershell
.venv/Scripts/python.exe -m phase12_e2e.diagnose_storage --output ../audit/2026-11-02/evidence/mf45-diagnosis-final.json
```

The diagnostic validates the allowed host/port/database, opens a repeatable-read
read-only transaction with a five-second statement timeout, and rolls it back.
It exports schema names and counts only. Docker inspection selects identity and
mount metadata; environment credentials are never serialized.

Evidence: `audit/2026-11-02/evidence/mf45-diagnosis-final.json` and
`mf45-history-summary.json`. The existing guarded preflight remains unchanged.

Acceptance: a verified authoritative backup/rebuild decision, approved recovery
plan, preserved original volume, correct schema/constraints, reconciled clinical
and audit history, and successful guarded tests. These conditions are not met yet.
