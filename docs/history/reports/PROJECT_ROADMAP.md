# MediFlow release roadmap — 19 November 2026

| Order | Task | Priority | Dependency | Acceptance evidence | Status |
|---:|---|---|---|---|---|
| 1 | Review Stage 4 diff and publish a scoped PR | P1 | Reviewed commit boundary and publication authorization | PR head matches the reviewed snapshot and excludes credentials/evidence | Open |
| 2 | R16 observe hosted CI | P1 | Published PR | Both required checks succeed on that exact SHA | Blocked on 1 |
| 3 | R18 confirm shared search ownership, exposure and recovery | P1 | Service owner and maintenance approval | Client inventory, snapshot and independently verified disposable restore | Open |
| 4 | R18 migrate clients and enforce shared TLS/auth | P1 | 3 | Anonymous access rejected, scoped client works, counts/fingerprints preserved, rollback verified | Blocked on 3 |
| 5 | R15 run authorized source-pinned live evaluation | P1 | Fixed dataset/model/thresholds, authorized quota and data | New run ID, documented quality/cost/latency and unchanged gate passes | Blocked on quota |
| 6 | Rerun full guarded release-snapshot acceptance | P2 | Isolated guarded DB and reviewed head | Connected, lifecycle, regression and security results recorded with exits and skips | Open |
| 7 | Scan backend, dev and image dependencies | P2 | Supported scanners/advisory access | Findings triaged and accepted or remediated | Open |
| 8 | Expand browser acceptance for extensions and accessibility | P2 | Disposable synthetic accounts/data | Recorded workflows or explicit scope exceptions | Open |
| 9 | Rehearse staging recovery and centralized alert delivery | P2 | Representative staging and owners | Restore plus external alert from induced failure | Open |
| 10 | Confirm operational and clinical release sign-off | P1 | 2, 4, 5, 6, 7, 8, 9 | Release owner signs off on evidence and residual risks | Blocked |

R1–R14 were exercised within the recorded Stage 1–3 scopes. R17, R19 and R20 passed within the disposable Stage 4 scope. Work estimates are deferred until the service, provider and release boundaries are agreed.

## Historical roadmap — 17 November 2026

The initial task definitions and estimates below are retained as baseline history.


# Project roadmap

Date: 17 November 2026. Effort is engineering time for someone who already knows this repository. It is not a delivery date. External blockers are the Next.js upgrade decision, provider quota, and a database that is allowed to receive writes.

Do these in order. Later stages assume stage 1 did not mutate the protected database.

## Stage 1 — Critical blockers

| Task ID | Task | Priority | Dependencies | Effort | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| R1 | Leave port 5543 alone. Do not run plain pytest, Alembic, or `GraphRuntime.create` against it | P1 | None | 1 hour to document the guard in the local shell | A written operator note, and a failing test if `TEST_DATABASE_URL` host is 5543 under the legacy conftest | Done 17 Nov (Stage 1): `app/db/safety.py` guard, `DATABASE_SAFETY_REPORT.md` |
| R2 | Upgrade Next.js and the matching ESLint config, then rerun typecheck, Vitest, and build | P1 | User approval of the upgrade | 0.5–1 day | `next build` exits 0 without a security fatal, and the login browser check still passes | Done 17 Nov, 16.4.6. Authenticated browser flows blocked on R5 (`NEXTJS_UPGRADE_REPORT.md`) |
| R3 | Decide the commit boundary for the uncommitted tree. Exclude `.env`, quota files, and raw model output | P1 | R1 | 1–2 days of review | `git status` clean except ignored secrets, and HEAD contains the audited code | Done 17 Nov: 8 approved local commits, tree clean, not pushed (`GIT_CHANGE_AUDIT.md`) |
| R4 | Identify which process owns Qdrant, Elasticsearch, and both Postgres ports before any Compose command | P1 | None | 2–4 hours | A note that maps port to process or container without starting a second copy | Done 17 Nov (`INFRASTRUCTURE_PORT_OWNERSHIP.md`) |

## Stage 2 — Functional completeness

| Task ID | Task | Priority | Dependencies | Effort | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| R5 | Start the API only on a disposable database whose checkpoint setup is allowed | P1 | R1, R4 | 1 day | `/api/v1/health` and `/api/v1/ready` respond, and the target database identity is recorded | Pending |
| R6 | Walk one synthetic path: login, patient, encounter, intake, workflow, review, draft, submit, finalize | P1 | R5, R2 | 1–2 days | Browser and network evidence for each step, using synthetic names only | Pending |
| R7 | Add a screen or an explicit in-product action for the real workflow-action API, and keep the graph mock from writing clinical rows | P1 | R6 | 2–3 days | An authorized replay is idempotent, and an unapproved call is rejected | Pending |
| R8 | Show the interview-to-encounter intake transfer in the UI, or implement a tested transfer | P2 | R6 | 1–2 days | A completed interview does not silently create intake, and the operator path is visible | Pending |
| R9 | Preserve verified facts when grounding rejects a neighboring claim. Add the regression from the captured pilot response before any new live call | P1 | None for the offline test | 2–4 days | The captured pilot failure is a passing offline regression without weakening citation checks | Pending |
| R10 | Query the existing 43-item indexes with a known synthetic question and record the returned citations | P2 | R4 | 0.5 day | The answer cites chunks that are actually in the index | Pending |

## Stage 3 — Reliability and quality

| Task ID | Task | Priority | Dependencies | Effort | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| R11 | Verify a dummy-hash path for unknown emails | P2 | R5 | 0.5 day | A test shows `verify_password` runs when the user is missing, without a timing flaky assertion | Pending |
| R12 | Format `phase12_e2e/rebuild_synthetic.py` and collapse the two status badge imports | P3 | None | 0.5 day | `ruff format --check` passes and one badge module remains | Pending |
| R13 | Re-run MCP, orchestration durability, and billing tests on the disposable database | P1 | R5 | 1–2 days | JUnit saved, with failures left visible | Pending |
| R14 | Run the guarded acceptance runner only after port 5560 is the documented container | P1 | R4 | 1 day | The summarizer accepts an unfiltered run, or the failure is preserved | Pending |
| R15 | Run a new source-pinned live benchmark only after R9 and an explicit quota decision | P1 | R9, provider quota | 1 day plus provider time | A new run id, unchanged thresholds, and no claim until the gate passes | Blocked on approval and quota |

## Stage 4 — Production hardening

| Task ID | Task | Priority | Dependencies | Effort | Acceptance criteria | Status |
|---|---|---|---|---|---|---|
| R16 | Add CI for typecheck, lint, Vitest, Ruff, and the offline pytest list | P1 | R3 | 1 day | A pull request cannot merge with those commands red | Pending |
| R17 | Add an application image and a non-default configuration check for JWT, database, and traffic secrets | P2 | R5 | 2 days | The image starts against a scratch database and fails closed on placeholder secrets | Pending |
| R18 | Turn on Elasticsearch security and replace Compose passwords before any shared network | P2 | R4 | 1 day | The local stack refuses anonymous cluster access | Pending |
| R19 | Export the process-local metrics or document that they are single-process only | P2 | R5 | 1 day | A readiness failure is visible outside the API log | Pending |
| R20 | Write the operator runbook from the commands that actually passed | P3 | R6, R14 | 0.5 day | A new engineer can boot a disposable stack without touching 5543 | Pending |

## Suggested order

R1 and R4 first, in parallel with the Next.js upgrade decision (R2). Then R3, so the reviewed tree is the one that gets a disposable database. Then R5, R6, R9, and R13. Live model work (R15) stays behind R9 and an explicit spend approval. Release work (R16–R20) follows a green disposable rehearsal, not before.

## Out of scope unless the draft PRGD is accepted

SSO, MFA, additional clinical roles, independently deployed agents, a 500-user concurrency target, and regulatory certification. They are visible in `MediFlow_PRGD (2).docx`, which is marked Draft for Mentor Review. They are not in the 76.5% denominator.
