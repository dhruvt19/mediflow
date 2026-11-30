# Disaster recovery (AUD-038)

Status, 27 November 2026: this is a plan, not a tested capability. Only the
local database restore was exercised
([BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md)). No staging or production
environment exists. No DR owner, incident commander or communication list
has been named.

## Objectives

| Objective | Target | Source |
| --- | --- | --- |
| PostgreSQL RPO | 15 min or less | NFR-013 |
| PostgreSQL RTO | 4 h or less | NFR-013 |
| Availability | 99.5% during hospital operating hours | NFR-003 |
| Patient attachments | same RPO as the database | AUD-038 decision (they are clinical records) |
| Knowledge indexes | rebuild within the RTO | knowledge corpus only, no patient data |

The compose target cannot meet the RPO, because it has no WAL archiving (see
the gaps). The AWS target is designed to meet it, but that has not been
measured.

## Scenarios

| Scenario | Compose response | AWS response | Expected RPO / RTO |
| --- | --- | --- | --- |
| Bad migration or accidental data change | restore the pre-release dump into a new database | PITR to just before the change, new instance | compose up to 24 h / 1-2 h; AWS 5 min or less / 1-2 h |
| Database corruption | newest verified dump into a new database | PITR or snapshot to a new instance | as above |
| Container or task crash | `restart: unless-stopped`, healthchecks | ECS replaces the task; circuit breaker on deploys | 0 / minutes |
| Availability-zone loss | n/a (single host) | RDS Multi-AZ failover; ECS reschedules in other AZs; EFS is regional | 0 / about 1-2 min DB failover |
| Host loss | new host, restore from **off-host** copies (not implemented: see gaps) | n/a | compose: unbounded today |
| Region loss (ap-south-1) | n/a | restore the AWS Backup copies in ap-south-2 into a new stack | up to 24 h (daily copy) / several hours, **not rehearsed** |
| Ransomware or malicious deletion | off-host immutable copies (not implemented) | AWS Backup vault lock (optional, off by default), deletion protection | depends on the lock |
| Credential compromise | rotate the secret files, re-run `migrate`, restart | rotate in Secrets Manager, migrate task, roll services | n/a |
| Search index loss | `python -m app.rag.cli ingest` | same, against the replacement tier | 0 (rebuildable) / ingest time |

## Recovery procedure (database and attachments)

1. **Declare** the incident and stop writers: proxy, frontend, api,
   maintenance and backup on compose, or scale the ECS services to 0. This
   prevents a split-brain between the old and the restored data.
2. **Preserve** the damaged state. Never restore over it (the MF-45 lesson):
   snapshot the volume or instance first.
3. **Choose** the recovery point: the newest verified backup or PITR time
   before the damage. Record it in the incident log.
4. **Restore** into a **new** database or instance, using the procedures in
   [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md).
5. **Verify** before switching:
   * the `restore_drill.py` checks (Alembic head, row counts against the
     manifest) or their equivalent on RDS;
   * the API's own startup check (`database.startup.verified` with the
     expected `schema_revision`);
   * a smoke test (login, patient list, open one encounter).
6. **Switch:** point `database_url` and `migration_database_url` at the
   restored database, run `migrate` (it re-grants the roles), restore the
   attachments, and start the services.
7. **Re-protect:** confirm the next scheduled backup succeeds. Then reconcile
   Terraform with the restored resources.
8. **Review:** record the achieved RPO and RTO, and file any corrective work.

## Region failover (AWS, not rehearsed)

1. In ap-south-2, deploy the same Terraform with a DR `tfvars`: region
   `ap-south-2`, new CIDRs, DR KMS keys, the same image digests (replicate
   ECR, or push to an ap-south-2 registry), and a new certificate.
2. Restore the newest copied RDS and EFS recovery points from the
   `<name>-dr` vault. Then follow steps 5-7 above.
3. Re-create the operator-managed secrets (LLM key, search credentials) in
   ap-south-2. Keep them escrowed so this step is possible.
4. Move DNS to the new ALB.
5. Rebuild the search tier and re-ingest the knowledge corpus.

Not covered: Cognito user pools are regional. A DR region needs its own pool
and an export of users. That does not matter until SSO is integrated; then it
must be designed.

## Testing cadence

These cadences are planned; none has started.

| Exercise | Frequency | Evidence |
| --- | --- | --- |
| `restore_drill.py` on the newest backup (compose) or a PITR restore (AWS) | monthly, and after backup or PostgreSQL changes | `docs/operations/restore-drill-<date>.log` |
| Full-stack restore on staging with production-sized synthetic data | quarterly | measured RTO and RPO against NFR-013 |
| Region failover tabletop, then a live exercise | twice a year | runbook updates |

## Gaps

These items are not done.

* No named DR owner, incident commander, escalation list or communication
  templates. These need real people.
* Compose: no off-host or immutable copies, no WAL archiving, no
  encryption of dumps before shipping.
* AWS: nothing deployed; restore steps are written but not rehearsed; vault
  lock is off by default (decide between governance and compliance mode);
  Terraform reconciliation after a restore is manual.
* The search tier on AWS is undecided (PRODUCTION_DEPLOYMENT.md, "Search
  tier").
