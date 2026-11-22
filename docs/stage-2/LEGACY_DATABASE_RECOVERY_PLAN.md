# Legacy database recovery decision

Status: PREPARED; no source cutover authorized or performed.

After the approved Docker recovery, legacy `mediflow-postgres` reported an invalid checkpoint and was stopped. The initial Stage 2 baseline reported it healthy. Corruption is therefore not proven to predate Stage 2. Some retired originals had been reactivated and shared source volumes, but the causal root of this failure is not established. No WAL reset or source repair has been attempted.

The application is configured for the separate database on 5545. Its original cluster identity and 27 tables passed post-recovery read-only checks. This does not resolve the legacy database incident.

Preservation completed: all original container IDs, image IDs, published bindings and persistent volume mappings were retained. The stopped legacy volume was archived with a read-only mount into the private Stage 2 baseline. The archive contains PG_VERSION and pg_control, is 149,480,448 bytes, and has SHA256 `67dbd9d3ab14b6f6024cf2838a33574c65b4deb98dd136abae2dac612ed886d9`. The raw archive and credentials remain outside Git.

The three Stage 1 logical backups were checksum verified and restored into a newly created, labelled, unexposed candidate volume/container. Original roles were restored privately. The restored database table counts are 17 for mediflow, 4 for mediflow_test and 0 for postgres. The candidate has no host port binding, used network `none`, and was stopped after verification. It includes a new bootstrap recovery role; that role and credential require an explicit disposition before cutover. Evidence: `audit/stage-2/legacy-recovery-candidate.json` and `legacy-forensic-preservation.json`.

The logical backups were made on 19 November 2026. Data created after those backups is not proven recoverable; a restored table count does not establish data equality with the last healthy source. The recovery point may exceed the Stage 0 RPO. Preserve the corrupt source and its forensic archive for further recovery investigation rather than replacing them silently.

A separate decision is required to accept that possible loss and choose either further forensic recovery or a tested candidate cutover. Before any cutover, verify application references to the legacy service, exact schemas/owners/extensions/data integrity, desired credentials, old/new names and bindings, rollback steps, backup age and accepted loss. Source data must remain retained. Revalidate 5543/5545, authentication, access boundaries and all original quota leases afterward. Do not switch the configured 5545 application database as a side effect.

The six retired originals remain stopped and retained. Preventing their accidental reactivation needs a separately reviewed removal or isolation procedure that first preserves configuration and writable-layer contents and retains every original volume. No such container deletion has been performed by this plan.

## Additional isolated investigation on 22 November 2026

Read-only `pg_controldata` and `pg_waldump` on a separately labelled, network-isolated copy found that the control file identifies checkpoint `0/177D1D88`, but that WAL location contains a standby running-transactions record. The immediately preceding record, `0/177D1D10`, is a shutdown checkpoint with matching transaction metadata. This narrows the investigation; it does not establish causal attribution, complete recovery or business-data equality. Private evidence is retained in `audit/stage-2/legacy-readonly-investigation.json` and the associated WAL diagnostics; raw control metadata is not published.

A second isolated experimental container was created but remained in `created` state, with no database server start and no completed recovery receipt. It is retained for inspection. Its proposed reconstructed backup metadata is explicitly experimental, not an authentic base-backup record. It must not be used to certify recovery. No original-volume modification, WAL reset, source replacement or cutover occurred. The failed source and verified archive remain preserved; the Stage 2 recovery gate stays open.
