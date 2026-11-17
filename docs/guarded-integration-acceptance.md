# Guarded integration acceptance

Date: 2 November 2026. Status: **passed on the isolated acceptance target**.

## Final result

- Connected: **28 passed**, zero failures/errors.
- Security: **214 passed**, zero failures/errors.
- Full regression: **2,384 passed, one deliberate live-provider skip**, zero
  failures/errors. The run was unfiltered and covered all 2,385 collected tests.
- Lifecycle: **23 passed**, zero failures/errors.
- Admission/transport guard regressions: **14 passed**.
- Changed-code Ruff lint/format and Pylint error checks passed.

The independent summarizer verified all suite exits, JUnit, unfiltered
selection metadata and preservation artifacts. All **12,805 rows present before
the accepted connected run** remain unchanged across every suite's before/after
snapshots. Per-suite pre-existing row counts were 12,805 (connected), 13,100
(security), 18,988 (regression), and 18,978 (lifecycle). The order differs because
lifecycle completed before the final regression rerun. All six checked schema
categories, including trigger/function definitions, match.

Machine-readable evidence: `audit/2026-11-02/acceptance/acceptance-summary.json`.
The summary includes SHA-256 hashes for JUnit and invariant artifacts. Suite
counts overlap; they are not a count of distinct tests across all suites.

## Environment and preservation

Acceptance uses only `127.0.0.1:5560/mediflow_acceptance` and the existing
`phase12_acceptance` checkpoint namespace. The new container and volume have
an explicit purpose label and a private identity manifest. Admission verifies
container ID, image, volume, loopback binding, role and PostgreSQL cluster ID.

The historical port-5543 guard was not broadened. Its damaged volume remains
stopped; the approved development database on port 5545 is not a test target.
No local `.env` or `.env.test` was edited. Only the one-time setup migrated the
fresh acceptance database and initialized its checkpoint namespace. Suites
reject schema creation/destruction and checkpointer setup.

Unrelated synthetic baseline rows existed before testing, including a user,
patient, encounter, intake, clinical document, immutable revision and audit.
Every suite compares all pre-existing primary-key row hashes and schema
definitions before/after. The schema comparison includes tables, columns,
constraints, indexes, triggers and stored-function bodies. Newly generated
immutable history and its foreign-key parents remain. Cleanup removes only
explicitly owned mutable records. Re-runs keep this accumulated data.

The regression adapter exports the ordinary data/client fixtures without
registering the legacy DDL lifecycle. It uses real commits and scoped insert
ownership, so independent readers can observe MF-04's atomic checkpoints.
It restores the admitted environment after importing legacy fixture helpers;
those helpers cannot redirect acceptance to `.env.test` storage.

## Scope

Connected acceptance exercises real bearer authentication, encounter intake,
workflow start, human review, bounded regeneration, terminal rejection,
approval, document submission/finalization, deterministic actions and keyed
retries. PostgreSQL, LangGraph/PostgresSaver and Hybrid RAG are real. Model
completions use the existing deterministic fake boundary.

Security acceptance covers authorization/IDOR, replay authorization, invalid
transitions, tamper attempts, concurrent finalization/actions, request limits
and adversarial AI inputs. The full regression runs all tests under `backend/tests`.
The runner clears the provider key and disables live evaluation. Synchronous
and asynchronous real HTTPX transports cannot contact external hosts; mock
and ASGI transports remain usable for adapter tests. This is not a general
network sandbox or live-model safety acceptance.

## Repairs found by acceptance

- Updated test clients to send the reviewed regeneration round. Checkpoint
  assertions now require the current checked generation rather than stale
  generation zero. No safety assertion was removed.
- Direct-service concurrency setup now explicitly commits the workflow start,
  as required by MF-04's caller-owned transaction contract.
- The fake-model CLI metric test supplies an explicit synthetic opt-in Settings
  object and injected FakeLlmClient. It does not enable a real provider or alter
  metric thresholds, labels or the baseline.
- The existing evaluation source guard remains unchanged. Credential-content
  checks now stay inside Settings; evaluation receives only their boolean
  result. Existing artifact credential-leak checks still run.
- User listing now orders by full name **and user ID**, so equal names have
  stable offset pagination. Tests traverse all pages and reject duplicate IDs.
- Reused cross-module E2E identities now receive a unique synthetic suffix per
  case. The corrected duplicate check must reject old registrations; tests
  retain their workflow, isolation, retrieval and audit assertions instead of
  bypassing that clinical identity protection or clearing old data.
- Registration's confirmed-identity check now applies demographic and strong
  identifier conditions in SQL before a two-row decision bound. The old broad
  25-candidate UI search could hide the true duplicate behind household-phone
  matches. The public candidate-list bound remains unchanged. Two confirmed
  matches still require manual resolution. New PostgreSQL regressions cover
  the hidden-after-25 and multiple-confirmed-match cases.

The first full run preserved all 751 pre-existing rows and schema but found
11 failures in old test setup/contracts. A subsequent full run preserved all
6,803 pre-existing rows and schema and exposed the two actual data-growth bugs
above. Their focused guarded tests passed: 19 passed, 2,366 deselected. This
focused result is not represented as full regression acceptance.

A further full run exposed four fixed-identity E2E fixtures, now correctly
rejected by duplicate detection. That failed attempt was retained under
`attempt-reused-identities-regression`. Those fixtures were made unique without
removing their assertions. The subsequent complete unfiltered regression passed.

## Evidence and commands

Run the suites sequentially as documented in `backend/phase12_e2e/README.md`.
Final unfiltered evidence directories are:

- `audit/2026-11-02/acceptance/accepted-connected`
- `audit/2026-11-02/acceptance/accepted-security`
- `audit/2026-11-02/acceptance/accepted-regression`
- `audit/2026-11-02/acceptance/accepted-lifecycle`

Each contains JUnit, `selection.json` (with no focus filter), and
`database-invariants.json`. Exit codes are adjacent to these directories.
`.venv/Scripts/python.exe -m phase12_e2e.summarize_acceptance` independently checks successful
exits, complete selections, JUnit and preservation artifacts, then emits the
machine-readable `acceptance-summary.json`. It refuses failed or unexpectedly
skipped evidence. Original failed runs remain available for traceability.

The one deliberately excluded test requires a real external LLM provider.
It must remain skipped under the no-paid-provider constraint and is not counted
as passing. This acceptance does not recover MF-45's original records, certify
production deployment, measure load capacity, or replace browser/accessibility
UAT and live-provider evaluation.

## Final local state

The acceptance container is stopped with its evidence and volume retained.
The damaged container remains stopped; its cold archive SHA-256 is still
`33e631e8047dac1ba4d687dde1e6661db373fbb307a6517b0ca19b23af2f4914`.
The approved development database remains on 5545. The task-owned backend was
restarted to load the patient-matching and directory fixes. No commits, storage
resets, production deployment or paid provider calls occurred. Earlier
uncommitted work was retained. Local health/login smoke evidence is separate
from the guarded integration results.
