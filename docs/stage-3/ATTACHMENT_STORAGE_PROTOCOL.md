# Attachment storage protocol (S03.05–S03.06)

Status: implemented in Stage 3. Fixes audit finding A10.

## Problem

Attachment bytes live on the filesystem; the catalogue row and audit event live in PostgreSQL. The two cannot share a transaction.

- **Delete:** `PatientFileService.delete_file` removed the bytes first, then deleted the row and wrote the audit event, and the API committed afterwards. A row, audit or commit failure left a surviving row with no bytes.
- **Upload:** bytes were written, then the row and audit event. Only a row-creation failure removed the bytes, so an audit or commit failure left an object that no row described.

`tests/test_stage3_preservation.py` reproduces the row, audit and commit cases for deletion and the audit case for upload. Its failing run on the unfixed code is retained as `reports/stage-3-data-integrity/evidence/s03-01-red-before-fix.xml`.

## Invariants

1. A committed `patient_files` row always has its bytes. Bytes are durable before the row can commit, and bytes are deleted only after the row's deletion has committed.
2. Physical deletion is authorized, recorded and retryable. It is driven by a committed job row, never by an in-request side effect that a rollback cannot undo.
3. Every object either has a committed row, has a pending deletion job, or is reclaimed by reconciliation after a retention period. No object is ever deleted while a row references it.

## Deletion: transactional tombstone and outbox (S03.05)

In the request transaction:

1. Load and authorize the row (admin only, unchanged).
2. Delete the catalogue row.
3. Insert a `patient_file_deletions` job with `state = 'pending'`. It records the stored object name, the size and SHA-256 being deleted, the patient, the file ID and the authorizing user. `stored_filename` is unique, so one object gets one job.
4. Write the `patient_file.deleted` audit event, including the job ID.
5. Commit, through `IdempotencyService`, exactly as before.

A failure in steps 2–5 rolls everything back. The row, its bytes and the absence of a job all survive together.

After the commit, the endpoint processes the job it just created, in a new transaction. A worker (`python -m app.storage_cli process-deletions`) processes any job left `pending`. Processing:

1. Claims the job with `SELECT … FOR UPDATE SKIP LOCKED`, so two processors never run the same job at once.
2. **Re-checks** that no `patient_files` row references the object. If one does, the job becomes `blocked` and the bytes stay.
3. Deletes the bytes. A missing object counts as success, so deletion is idempotent.
4. Marks the job `completed` and commits.

| Failure point | Result | Recovery |
|---|---|---|
| Row delete, job insert, audit or commit fails | Full rollback; row and bytes intact | None needed |
| Crash after commit, before byte deletion | Job `pending`; bytes present | Worker deletes and completes it |
| Byte deletion fails | Job stays `pending`, `attempts` and `last_error` recorded | Worker or operator retry |
| Crash after byte deletion, before job completion commit | Job `pending`; bytes gone | Next run's delete is a no-op; job completes |
| Duplicate or concurrent processing | `SKIP LOCKED` plus idempotent delete | Converges to one `completed` job |
| Another row references the object | Job `blocked`; bytes kept | Operator investigates; retry re-checks |

Audit: the domain event `patient_file.deleted` is written once, in the request transaction. Job rows are never deleted. Their state, attempts, error and completion time are the evidence of physical deletion.

### Operator access

- `GET /api/v1/patient-file-deletions?state=…`: admin only; lists jobs.
- `POST /api/v1/patient-file-deletions/{job_id}/retry`: admin only, with an idempotency key. It re-runs processing for a `pending` or `blocked` job, with the same reference check, and records a `patient_file.deletion_retried` audit event.

Neither endpoint can delete a job, edit its history, or skip the reference check.

## Upload: temporary objects and compensation (S03.06)

1. `LocalFileStorage.store` writes to `incomplete/<random>.part`, measures size and SHA-256 while streaming, enforces the size ceiling, `fsync`s, and only then moves the object to its final name with `os.replace`. This part is unchanged and already atomic.
2. The service compares the measured size and SHA-256 with the values the API hashed for the idempotency fingerprint. A mismatch (the stream changed) discards the object and fails the request.
3. The service creates the row and writes the audit event. **Any** exception before the service returns means the request transaction cannot commit, so the service deletes the object it just stored and re-raises. Before Stage 3 this covered row-creation failure only.
4. The API commits.

A failure of the commit itself is ambiguous, because the server may have committed. The service therefore never deletes bytes after the commit is attempted. Reconciliation removes such an object only if no row references it.

## Reconciliation and retention

`python -m app.storage_cli reconcile [--apply] [--retention-hours N]` (default 24 hours):

- **Orphan objects:** no row and no pending job references them, and they are older than the retention period. Reported, and deleted with `--apply`.
- **Stale temporary files:** `incomplete/*.part` older than the retention period. Reported, and deleted with `--apply`.
- **Missing objects:** rows whose bytes are absent. Reported only, never auto-fixed, because they are evidence of an earlier fault.
- With `--verify-checksums`, rows whose stored size or SHA-256 no longer match are also reported.

The retention period is the safety margin for the only race left: an object written moments before a slow transaction commits its row. Each candidate is re-checked against the database immediately before it is deleted. The default dry run makes no changes.
