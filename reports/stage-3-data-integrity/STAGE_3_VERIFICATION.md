# Stage 3 data-integrity verification

Date: 26 November 2026. Branch: `claude/stage-3-data-integrity`, from `master` at `9579ca9`.

**Status: implementation complete; local real-store verification PASS; hosted CI pending.** Both reproduced data-loss scenarios (A02 knowledge ingestion, A10 attachment deletion) now pass as preservation tests. The documented consistency protocols survive a process kill at every publish, delete and commit boundary on owned, disposable PostgreSQL, Elasticsearch, Qdrant and file storage. Hosted CI has not yet run this branch; the new `integrity` suite is wired into the acceptance job.

## Exit gate

| Gate | Result | Evidence |
|---|---|---|
| Both original loss reproductions pass as preservation tests | PASS: 7/7 fail on the unfixed code, 7/7 pass after the fix | `evidence/s03-01-red-before-fix.xml`, `backend/tests/test_stage3_preservation.py`, offline suite |
| Real-store crash, rollback and replay tests prove the documented protocol | PASS: 217 passed, 0 skipped, 0 failed | `evidence/s03-08-integrity-suite.xml`, `evidence/s03-08-integrity-checks.jsonl` |

## Tasks

### S03.01 Regression tests from both reproductions: done

`backend/tests/test_stage3_preservation.py` restates `reproduce_ingestion_loss.py` and `reproduce_file_loss.py` as invariants. Commit `d959e13` added them. Commit `2b05e76` changed the A02 embedding case to re-ingest *changed* content: the new design treats an identical replay as a no-op and never embeds, so the original same-content input could no longer reach the embedding step. The tests were re-run on the unfixed code: all seven fail, each on its invariant assertion. Only the wiring helpers changed after that; no assertion did.

Real disposable-store tests complement them: `backend/phase12_e2e/test_stage3_integrity.py`.

### S03.02 Generation lifecycle design: done

`docs/stage-3/KNOWLEDGE_GENERATION_LIFECYCLE.md`. States run `staging → validated → active → retired → purged`, and failed runs go to `abandoned → purged`. The publication record is the single `active` row in `knowledge_generations`, guarded by a partial unique index. Each retrieval request reads that row once and queries the same generation in both indexes. The design does not claim that a SQL transaction commits Qdrant and Elasticsearch atomically.

### S03.03 Safe ingestion publication: done

Ingestion runs prepare, replay check, embed, stage, read-back validation and compare-and-swap publish. Physical IDs are per generation, so staging never touches the active data. Validation compares per-chunk `content_sha256` read back from both indexes against the manifest. Publication takes a PostgreSQL advisory lock plus a compare-and-swap against the base generation. The previous generation is retained for a 15-minute reader grace period, and the latest retired generation is kept for rollback. Commit `f63f929`.

### S03.04 Update, delete and partial failure: done

These cases are covered by `tests/test_stage3_knowledge_generations.py` (in memory, 20 cases) and the real-store suite:

- updates, superseded versions and removed documents;
- embedding failure, wrong embedding dimension, and one-backend write failure;
- timeouts, lost and corrupted writes, and read-back outages;
- purge failure with a later retry, and unexpected errors;
- crashes before and after publish, identical replay, and concurrent publishers;
- a publish landing mid-request, rollback, and unversioned legacy data.

In every case the last usable corpus stays retrievable from both backends.

### S03.05 Durable attachment deletion: done

The row deletion, a `patient_file_deletions` job and the audit event commit together. Bytes are removed after the commit by a processor that:

- claims the job with `SKIP LOCKED`;
- re-checks that no surviving row references the object, and marks the job `blocked` if one does;
- deletes idempotently.

`docs/stage-3/ATTACHMENT_STORAGE_PROTOCOL.md`; commit `3be2d54`.

### S03.06 Recoverable upload and rollback: done

Each upload is written to a temporary object, with its size and SHA-256 measured, then renamed atomically. The measured values must match the request fingerprint. Any in-request failure removes the object. An ambiguous commit failure is left to reconciliation, which is a dry run by default, reclaims only objects older than the retention period that no row or job accounts for, re-checks each one before deletion, and reports missing or altered bytes without repairing them.

### S03.07 Domain invariants and concurrency: done; no new migrations were needed for existing domains

| Invariant | Enforced by | Verified on the disposable PostgreSQL by |
|---|---|---|
| Live schema equals the models, including Stage 3 tables (60 FKs, 12 unique, 51 check, 1 exclusion, 1 partial unique index) | Alembic migrations | `test_live_schema_matches_models_including_stage3_tables`: zero differences. LangGraph-owned checkpoint tables are excluded; Alembic never manages them. |
| Stage 3 migrations reverse cleanly | `downgrade()` in both revisions | `evidence/s03-07-migration-rollback-rehearsal.json`: head → `5a1f8c3b7d29` → head |
| At most one active knowledge generation | `uq_knowledge_generations_single_active` | `test_database_refuses_a_second_active_generation` |
| No overlapping scheduled appointments per doctor | exclusion constraint `ex_appointments_doctor_time_overlap` | `tests/test_appointments.py` (including concurrent requests), `tests/test_appointment_error_classification.py` |
| Payments cannot exceed the balance, including under concurrency | `SELECT … FOR UPDATE` on the invoice | `tests/test_billing.py::test_concurrent_payments_cannot_both_spend_the_balance` and overpayment tests |
| Document, proposal and intake version conflicts | compare-and-swap `UPDATE … WHERE version = :expected` | `tests/test_clinical_documents.py`, `tests/test_clinical_proposal_decision.py`, `tests/test_clinical_proposal_persistence.py`, `tests/test_patient_intake_concurrency.py` |
| Idempotent replay re-checks authorization before returning a stored response | `IdempotencyService.run(authorize=…)` plus route guards | `tests/test_idempotency.py`; `test_real_delete_commits_job_then_removes_bytes_once` (a doctor's replay is refused with 403) |
| Domain write and audit event are atomic | one session per request, committed only by `IdempotencyService` | `test_real_audit_failure_rolls_back_row_job_and_keeps_bytes` and `test_real_audit_failure_rolls_back_unrelated_domain_write` |
| One deletion job per stored object | unique `patient_file_deletions.stored_filename` | schema comparison |

Patient-identity serialization (the advisory lock in `PatientRepository`) and document-finalize concurrency (`phase12_e2e/test_security_surface.py`) were not re-run in this suite; the existing security suite covers the latter.

### S03.08 Outbox and consistency recovery: done

A child process kills itself with `os._exit` at each boundary, so no cleanup handler runs. The parent then inspects durable state and runs recovery.

| Boundary | Immediately after the kill | After recovery |
|---|---|---|
| Ingestion: after staging row, after Qdrant write, after Elasticsearch write, after validation | previous generation fully visible in both backends | garbage collection abandons and purges the run; a rerun publishes |
| Ingestion: after publish commit | new generation fully visible | garbage collection purges the old one; a rerun reports `unchanged` |
| Deletion: before commit | row, bytes and download intact; no job; no audit event | nothing to recover |
| Deletion: after commit | row gone; job `pending`; bytes present | worker completes the job once; one audit event |
| Deletion: after byte removal | job `pending`; bytes gone | worker completes it with an idempotent no-op |
| Upload: after store, and before commit | no row published; one orphan object | reconciliation reclaims it |

Duplicate and concurrent delivery also converges. Two workers racing for one job produce one claim, one attempt and one completion. Concurrent publishers produce one winner, and the loser is purged. Operators can list jobs and retry them only as administrators. Each retry is audited, and job rows are never deleted.

## Verification run (local, owned disposable resources)

- `python -m phase12_e2e.ephemeral_environment --suite integrity` created a new PostgreSQL 16.15 at head, plus authenticated Elasticsearch and Qdrant on tmpfs, from the pinned images. **217 passed, 0 skipped**, in 4 minutes 12 seconds. Owned containers were removed and no shared resource was touched (`evidence/s03-08-*-cleanup.json`).
- `python run_offline_tests.py`: **1,492 tests, 0 failures**, with 1 declared optional archival replay not run. Stage 2's hosted run reported the same replay. The isolation guards also passed: 14.
- Ruff lint and format are clean. The Pylint baseline gate passes, and tracked diagnostics fell from 73 to 69: the `ingest_chunks` broad-exception debt and `rag/cli.py:main` complexity debt are gone. Project mypy scope is clean. The CI workflow policy check passes.
- The protected PostgreSQL on 5543, the shared `mediflow-elasticsearch` and `mediflow-qdrant`, and the 5545 database were not used.

## Compatibility and upgrade

1. Run `alembic upgrade head`. This adds the `knowledge_generations` and `patient_file_deletions` tables only.
2. Run `python -m app.rag.cli ingest`. It publishes the first generation. Until then, retrieval reports `knowledge_not_initialized` instead of serving untracked data.
3. Optional: run `python -m app.rag.cli gc --purge-unversioned` to delete pre-Stage-3 index records, which retrieval never shows.
4. Schedule `python -m app.storage_cli process-deletions` and a periodic `reconcile`, which is a dry run unless given `--apply`.

API changes are additive: two admin-only routes under `/api/v1/patient-file-deletions`, `RetrievalResult.knowledge_generation_id`, and `IngestionReport.outcome` and its generation fields. Other behaviour changes:

- Re-ingesting an identical corpus is now `unchanged`.
- A new snapshot replaces superseded versions in what readers see; before, versions accumulated.
- Retrieval with nothing published raises "not initialized" instead of returning empty results.

## Remaining limits and follow-ups

- **Hosted CI** has not run this branch. The `integrity` suite was added to the acceptance job. PR #4's run on 26 November and `master`'s run on 22 November both failed in "production builds and artifact security" because the hosted runner lacked the 8 GiB free disk that image scanning requires. That is an infrastructure limit unrelated to these changes, and it may recur.
- **A11** (PRGD audit and approval semantics) is only partly addressed. Transaction/audit atomicity is verified. The requirements-to-test reconciliation for retrieval audit events, audit export and the approval semantics remains open.
- **Reader grace** is a time bound, not a lease. A retrieval request that outlives the 15-minute grace period could find its retired generation purged. Requests take seconds.
- **Reconciliation retention** (default 24 hours) is the safety margin for the one remaining race: an object written just before a slow transaction commits its row.
- **Performance:** retrieval now reads the publication row once per request. This was not measured.
- **Historical verifier:** `phase12_e2e/verify_clean_activation.py` still asserts the 2 November recovery database's old head. It is a historical operator tool, not part of CI, and was left unchanged.
