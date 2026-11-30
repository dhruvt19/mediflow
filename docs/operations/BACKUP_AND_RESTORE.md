# Backup and restore (AUD-038)

Until 27 November 2026, MediFlow backups were manual procedures. The MF-45
investigation ([../mf45-backup-recovery-verification.md](../mf45-backup-recovery-verification.md))
found **no external backup at all** when the Phase 12 database was damaged,
and the original records could not be recovered. This document defines the
automated replacement and records the restore drill that was actually run.

## Targets

The project requirements are NFR-013 (PostgreSQL RPO 15 min or less, RTO
4 h or less) and NFR-014 (daily full backup and continuous WAL).

| | Compose (single host) | AWS staging/production |
| --- | --- | --- |
| Full backup | daily `pg_dump -Fc` (`backup` service) | RDS automated backup, plus a daily AWS Backup snapshot |
| Continuous WAL / PITR | **none** | RDS PITR, transaction logs shipped about every 5 min, 14-day window |
| RPO | **24 h, does not meet NFR-013** | 15 min or less by design (not measured: not deployed) |
| RTO target | 4 h | 4 h |
| Off-host copy | **not implemented** (operator must ship the volume) | AWS Backup copy to ap-south-2 (Hyderabad), 35 days |
| Retention | 14 days, never fewer than 7 backups | PITR 14 d; daily 35 d; weekly 90 d; DR copies 35 d |
| Patient attachments | `files.tar.gz` with each dump | EFS in the same AWS Backup plan |
| Encryption at rest | host disk encryption (operator) | KMS (vault, RDS, EFS) |

Not backed up, by design:

* **Elasticsearch and Qdrant.** They hold the knowledge corpus only, never
  patient data. Rebuild them with `python -m app.rag.cli ingest` from the
  versioned corpus in the image.
* **The API's usage-control store.** These are rolling counters; they reset.
* **Secrets.** They are escrowed separately: the secret files are kept
  outside the backups, and Secrets Manager on AWS. A restore needs the
  matching secrets, or new ones plus a re-run of `migrate`, which re-sets
  the role passwords.

## The compose backup service

`deploy/compose/backup/backup.sh` runs in `postgres:16-alpine` as uid 70,
with a read-only root filesystem, no capabilities, and only the internal
`data` network. It logs in as `mediflow_backup`, which can only read. Each
run:

1. Opens a `REPEATABLE READ, READ ONLY` transaction and exports its snapshot.
2. Records, **inside that snapshot**, the `alembic_version` and the exact
   `count(*)` of every table in `public`.
3. Runs `pg_dump --format=custom --snapshot=<id>`. The dump and the recorded
   counts therefore describe the same instant, even under write load.
4. Checks the dump is readable with `pg_restore --list`, records its
   table-of-contents size, and computes its SHA-256.
5. Archives `patient-files/` (read-only mount of `api-data`) **after** the
   snapshot. Every attachment a dumped row refers to is included. Files added
   during the run are harmless extras.
6. Writes `<name>.manifest.json` **last**. A dump without a manifest is
   incomplete and is never restored.
7. Prunes: backups older than `BACKUP_RETENTION_DAYS` go, but the newest
   `BACKUP_KEEP_MIN` always stay.
8. Writes `metrics/mediflow_backup.prom`, which node_exporter publishes:
   * `mediflow_backup_last_success_timestamp_seconds`;
   * `_last_run_success`;
   * `_last_size_bytes`;
   * `_retained_count`.

It runs at start-up and then every `BACKUP_INTERVAL_SECONDS` (default 24 h).
A failure is retried after 15 minutes. The container healthcheck
(`backup.sh --check`) fails when the newest verified backup is older than
26 h.

Volume layout (`backups` volume, mounted at `/var/lib/postgresql`):
`dumps/` holds the dump, manifest and file-archive triples (mode 0700, uid
70); `metrics/` is world-readable for node_exporter.

### Backup alert

The Prometheus `MediflowBackupTooOld` alert (and the CloudWatch alarm
`<name>-backup-older-than-26h` on AWS) means the newest verified backup is
older than 26 hours. The RPO is already breached. Work through these steps:

1. Run `$C logs --tail 200 backup`. Look for a `backup.failed` event and its
   `reason`.
2. Check the database is up and the password still matches. `migrate`
   re-sets it from `backup_db_password` on every deploy.
3. Check disk space on the backup volume (`MediflowDiskSpaceLow`).
4. Take a backup now: `$C exec backup /bin/sh /opt/mediflow/backup/backup.sh --once`.
5. On AWS, check the failed job in the AWS Backup console. Its event also
   reached the SNS topic.

## Restore drill procedure

`scripts/ops/restore_drill.py` restores the newest complete backup into a
**brand-new throwaway** `postgres:16-alpine` container. It runs as uid 70,
with all capabilities dropped, on a random loopback port. The script checks:

* the SHA-256 and size of the dump against the manifest;
* that `pg_restore --list` is readable, with the recorded TOC size;
* the checksum, size and file count of the attachment archive;
* that `alembic_version` equals the manifest **and** the repository head;
* that the row count of every recorded table equals the count recorded at
  backup time.

It reports the RTO (start to verified database) and the backup age. It always
removes its container and volume. It refuses ports 5543, 5544 and 5545 (and
any `--protect-port`). It never reuses an existing container or database.
Its log never contains a credential.

On a compose host:

```sh
mkdir -p /srv/mediflow-drill && cd /srv/mediflow-drill
NEWEST=$($C exec -T backup sh -c 'ls -1t /var/lib/postgresql/dumps/*.manifest.json | head -n1')
BASE=${NEWEST%.manifest.json}
for f in "$BASE.manifest.json" "$BASE.dump" "$BASE.files.tar.gz"; do
  $C cp "backup:$f" . 2>/dev/null || true      # the archive exists only with attachments
done
python3 /path/to/repo/scripts/ops/restore_drill.py --backup-dir /srv/mediflow-drill \
  --log /path/to/repo/docs/operations/restore-drill-$(date -u +%F).log
```

Run it at least monthly, and after every change to the backup service, the
PostgreSQL major version or the schema tooling.

`scripts/ops/rehearse_restore_drill.py` rehearses the whole chain on a
workstation with Docker. It needs no existing database: it builds a hardened
throwaway source, runs the real migrate steps against it, writes synthetic
rows as the least-privilege login, and runs the real `backup.sh` three times
with a retention check. It then runs the drill and two negative drills, and
removes everything.

## Drill result, 27 November 2026 (local rehearsal)

The full output is in [restore-drill-2026-11-27.log](restore-drill-2026-11-27.log).
It was produced by `python scripts/ops/rehearse_restore_drill.py --log docs/operations/restore-drill-2026-11-27.log`
(exit 0).

| Step | Result |
| --- | --- |
| Source | throwaway PostgreSQL 16.15, uid 70, read-only rootfs, cap-drop ALL, data checksums |
| Deploy steps | `alembic upgrade head` (24 revisions, head `f3d6b8e2a915`), checkpoint schema v9, `mediflow_app` on 30 tables, `mediflow_backup` reads all data: all exit 0 |
| Least privilege | backup login INSERT refused ("read-only transaction"); API login `DROP TABLE` refused ("must be owner") |
| Backups | 3 runs of `backup.sh --once`, about 130 KB dumps, 301 TOC entries. Retention (keep-min 2, 14 days) pruned the copy aged 30 days and kept the newest 2. `--check` exit 0 |
| Point in time | the newest backup holds the patient written before it (4 patients). The patient written after it (live source: 5) is absent, as an RPO allows |
| Drill checks | checksum, TOC (301 = 301), attachment archive (2 files), `pg_restore` single transaction, Alembic (`f3d6b8e2a915` restored = manifest = repository head), row counts (30 tables, 17 rows, all equal): **all PASS** |
| RTO | **16.55 s** from drill start to a verified database. Breakdown: checksum 0.02, container start 3.77, server ready 7.67, TOC 0.70, archive 0.47, create DB 1.09, restore 2.17, verify 0.66 s |
| Negative drills | `--port 5544`: refused (exit 2). One flipped byte in the dump: checksum FAIL, restore not attempted (exit 1) |
| Cleanup | no `mediflow-aud038-*` container or volume left; the temporary secrets directory was deleted |

What this does and does **not** prove:

* It proves the backup, verification and restore **mechanics** end to end,
  with the real scripts, images and hardening.
* The data set is tiny and synthetic. 16.55 s says nothing about the RTO of a
  real database. Expect restore time to grow roughly with dump size; measure
  it on staging with production-sized synthetic data.
* It was a **local** rehearsal on Docker Desktop. The acceptance criterion
  asks for a drill **on staging**, which does not exist yet.
* It covers the compose path. RDS PITR, AWS Backup and EFS restores have not
  been exercised (not deployed).

## Restoring for real (compose)

Never restore over the live database. Restore into a **new** database, verify
it, then switch.

```sh
$C stop proxy frontend api maintenance backup             # stop writers
$C exec -T db createdb -U mediflow_owner mediflow_restored_20261127
$C exec -T db pg_restore -U mediflow_owner -d mediflow_restored_20261127 \
   --exit-on-error --single-transaction --no-owner --no-privileges < mediflow-<stamp>.dump
```

Then:

1. Point **both** `database_url` and `migration_database_url` at
   `/mediflow_restored_20261127`. Set `MEDIFLOW_DB_NAME` to the same name so
   that `backup` dumps the new database.
2. Run `migrate`. It is idempotent at head, and `provision_roles` re-grants
   both logins on the restored tables; `--no-privileges` skipped the grants.
3. Restore attachments:
   `$C run --rm --no-deps -T api /app/docker-entrypoint.sh sh -c 'mkdir -p /var/lib/mediflow/patient-files && tar -xzf - -C /var/lib/mediflow/patient-files' < mediflow-<stamp>.files.tar.gz`.
4. Start the stack and run the verification list in PRODUCTION_DEPLOYMENT.md.
   Keep the old database until the incident is closed.

On a **new host** (host lost), the freshly initialised, empty cluster is the
new database. Restore into the empty `mediflow` database that `initdb`
created, then continue from step 2.

## Restoring for real (AWS)

* **Point in time:** run `aws rds restore-db-instance-to-point-in-time` with
  `--source-db-instance-identifier <id>`, a **new** target identifier and
  `--restore-time <UTC>`. Pass the same subnet group, security group,
  parameter group and KMS key, with `--multi-az --deletion-protection`.
  Verify the restored instance with a one-off task (the drill checks:
  Alembic head and row counts). Then update the `database_url` and
  `migration_database_url` secrets to the new endpoint, run the migrate task
  (it re-grants roles), and roll the services. Reconcile Terraform afterwards
  (import the new instance, or rename it back): this step is manual and not
  rehearsed.
* **Snapshot or DR region:** in AWS Backup, restore the recovery point
  (primary or ap-south-2 copy) to a new instance or file system, then follow
  the same steps. EFS restores to a new file system or a recovery directory.
  Point the access points at it, or copy the files back.

## Gaps

These items are not done.

* **Compose has no continuous WAL archiving.** Use pgBackRest or WAL-G to
  object storage to reach NFR-013/014 on a single host.
* **Compose backups never leave the host.** Ship `dumps/` off-host (object
  storage with versioning or object lock). **Encrypt dumps** before they
  leave, for example with `age` to an offline key. Today they rely on host
  disk encryption only.
* **No staging drill exists**, and no drill with realistic data volume.
* **AWS restores are not automated or rehearsed.**
