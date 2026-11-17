# MF-45 backup investigation and clean database activation

Date: 2 November 2026. Original-record recovery is blocked. The user confirmed
that there are no external backups and approved activating the separate clean
database. No missing table was patched into the damaged cluster.

## Preservation

The original `mediflow-phase12-test-pg` container was stopped before a cold,
full-volume archive was created. Its `mediflow_phase12_test_data` volume was
mounted read-only in a network-disabled helper. The archive is outside Git:

`C:\Users\USER\.codex\mediflow-backups\20261102T060312Z\damaged-phase12-volume.tar.gz`

- Size: 28,418,935 bytes; 2,042 archive entries.
- SHA-256: `33e631e8047dac1ba4d687dde1e6661db373fbb307a6517b0ca19b23af2f4914`.
- Archive listing read-back passed. The checksum was verified again before
  restoring it into a fresh inspection volume on loopback port 5547.
- That restored snapshot booted successfully and allowed read-only checkpoint
  inspection. It preserves the damaged state; it is not a pre-loss backup.
- No migration, schema recreation, synthetic generation, or normal application
  startup ran against the original volume. It remains stopped.

## Backup search and candidate validation

The local search covered Downloads, Documents, Desktop and `.codex`, excluding
dependency and plugin trees. No separate MediFlow logical dump was found.
All 16 Docker volumes were inventoried read-only; 10 had PostgreSQL 16 data.
The older independent clusters have different PostgreSQL system identifiers.
The only matching cluster copy is the inspection restore created in this task.
This identifies physical cluster lineage; it cannot prove the absence of an
undiscovered logical backup. Historical row-hash manifests cannot restore rows.

The newest older application candidate, `mediflow-demo-pg`, was cold-cloned
with its source mounted read-only. Its isolated copy on port 5546 passed:

- All 22 current application tables are present.
- Alembic marker matches repository head `5a1f8c3b7d29`.
- Alembic metadata comparison found zero ORM schema differences, with type
  comparison enabled. This is not an independent audit of every database trigger.
- Its own two root workflows resolve their patient, encounter, intake, actor
  and document references.

It **failed as recovery for the protected database**. The protected snapshot
contains 1,684 root workflows. Against the demo candidate, zero of its 1,633
distinct patient references, 1,682 encounter references, 681 clinical-document
references, 1,682 intake references and 1,584 actor references resolve. The
candidate has only two patients and four users. It was not promoted. Both
inspection containers were stopped after validation; their volumes remain.

## Approved clean environment

After being told that all 22 tables were missing and no original records could
be recovered, the user approved the separate clean database previously built
and smoke-tested during the earlier rebuild attempt:

- Container: `mediflow-recovery-20261102`.
- Volume: `mediflow_recovery_20261102`.
- Endpoint: `127.0.0.1:5545/mediflow_recovery`.
- All application tables were created by the normal migration chain in that
  new environment. The damaged marker was not edited or reused to skip DDL.
- Only `DATABASE_URL` in the ignored backend `.env` was changed on activation.
- Existing synthetic administrator, doctor, patient, encounter and intake
  records belong to this new environment. They are not recovered records.
- Credentials remain outside Git in
  `C:\Users\USER\.codex\mediflow-recovery-20261102\accounts.json`.

The protected Phase-12 runner still requires port 5543 and its existing
checkpoint namespace. Its guard was not relaxed. Historical-workflow recovery
and full protected-database acceptance remain blocked. Do not relabel the clean
environment as a successful restore of the lost application records.

After dependency updates, the running application passed backend health and
doctor login, administrator login through the Next.js proxy, authenticated
patient page rendering, and patient creation/replay through the real proxy,
FastAPI and PostgreSQL. Exactly one new synthetic patient and one idempotency
record were saved. All 22 tables and the expected migration marker were
confirmed. No provider completion was invoked. This is a bounded smoke check,
not full workflow or protected-storage acceptance.

## Evidence and reproduction

Evidence is under `audit/2026-11-02/evidence`: `mf45-cold-snapshot.json`,
`mf45-snapshot-restore.json`, `mf45-backup-file-inventory.txt`,
`mf45-volume-inventory.json`, `mf45-candidate.json` and
`mf45-candidate-verification.json`.

New utilities in `backend/phase12_e2e` preserve the source, reject existing
restore destinations and use isolated loopback ports. Snapshot creation,
candidate cloning and snapshot restoration are one-shot operations; do not
rerun them over existing destinations. Reference verification performs only
reads and never resumes a workflow or calls a model provider.
