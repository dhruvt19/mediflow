> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 backup and recovery report

## Preservation and artifacts

Branch codex/stage-1-security-and-admission, original HEAD e9726a6b337feb24e740ef3539d5ceb8163c0637 plus existing dirty work. All 858 Git-visible source/artifact files and complete staged/unstaged binary diffs were copied/hash-verified before edits into the owner/SYSTEM-restricted private baseline. Private original container configurations and client environment were preserved before maintenance. No reset, force push, old-volume deletion or original-data reset occurred. Retained former containers are stopped, not concurrent writers against the retained volumes.

Raw dumps, provider-bearing environment, native snapshots, logical exports, role/password hashes and Sonar cold data are private. Public reports contain only checksums, metadata and evidence references. The repository/source snapshot intentionally excludes ignored original secrets; the specific client/server secret references were separately protected for approved maintenance. This is not general secret escrow.

## Actual recovery tests

- [Seven PostgreSQL database backups](../postgres-backup-restore.json): source-native pg_dump custom format plus private globals; each restored independently using no-owner/no-privileges, exit 0 and matching table counts. No coordinated cross-database recovery point or full role restore claimed.
- [Actual configured application dataset](../configured-database-recovery.json): service 5545, 27 tables; native backup restored independently with matching schema count. The original 5545 instance was never restarted. A separate owned persistent recovery volume/fixed localhost mapping was used for the application's outage/reconnection exercise.
- [Three Qdrant native snapshots](../qdrant-backup-restore.json): restored into independent authenticated 1.19.1 instance with matching points and vector configuration. Initial recovery path was rejected because it lay outside the permitted snapshot directory; corrected and rerun successfully. The original points/collections were not deleted; native snapshot files were added by the requested backup operation.
- [Elasticsearch supplemental export](../elasticsearch-recovery.json): 0/43/43 documents from three original non-system indices, metadata/private full source retained; exact content hashes matched independent recovered copies. These bounded read exports alone were not a cluster-wide native backup.
- [Actual Elasticsearch native snapshot](../latest-original-native-snapshot.json): after approved repository configuration, successful source snapshot includes global/security state. [Independent full restore](../original-native-es-restore-current.json) passed with matching original document hashes and restored scoped query identity 200/admin denial 403. The earlier original-cluster native snapshot gap is resolved.
- SonarQube: graceful stop, retained original named data/extensions volumes, private cold application-data copy; service restarts and auth denial verified. Functional restored-project/owner-login verification was NOT_RUN without the existing operator credential. Do not equate a cold copy with a proven complete application restore.

## Rollback and integrity

[Reviewed plan and rollback triggers](../../../docs/stage-1/approval-evidence/maintenance-plan-reviewed.md) and [current execution notes](../../../docs/stage-1/MAINTENANCE_PLAN.md) retain identities/volume checks, restricted replacement secrets and data-rollback procedures. Never restart the preserved insecure original on public bindings or run two writers against a volume. Restore original data only into owned recovery resources first; preserve network containment and actual operator credentials. SQLite backup rollback requires stopped writers and explicit accounting approval, because replaying old state can lose later valid usage.

[Restart evidence](../restart-verification.json) verifies all six maintained services, PostgreSQL schema/row-count fingerprints and full search/vector content hashes. [Synthetic write probes](../identity-write-verification.json) removed generated sentinels and confirmed original contents unchanged. Database outage/reconnection is tested on an owned restored copy, not on protected original 5545. The first tmpfs/dynamic-port recovery fixture was unsuitable for restart persistence and was retired; corrected named-volume/fixed-port fixture passed. Original quota bytes remain identical. No RPO/RTO or disaster-scale production recovery claim.

Native mechanism references: [Elastic snapshot/restore](https://www.elastic.co/docs/deploy-manage/tools/snapshot-and-restore), [Qdrant snapshots](https://qdrant.tech/documentation/snapshots/). Active Elasticsearch data-directory copies were never treated as valid backups.
