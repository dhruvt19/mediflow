# Stage 1 remediation tracker

Date: 17 November 2026. `[x]` means done and verified in this session. `[ ]` means open. **BLOCKED** and **AWAITING APPROVAL** are marked explicitly.

## Baseline

- [x] Git branch, HEAD, status and recent commits captured
- [x] Frontend and backend manifests, lockfile, and installed versions captured
- [x] Running containers, listeners, processes, volumes and networks captured, read-only
- [x] Environment files located and their database keys read with credentials masked
- [x] Differences from the prior audit recorded (`STAGE1_CRITICAL_BLOCKERS_REPORT.md`, "Changes since the prior audit")

## R4: service ownership (weight 20%), **Verified complete**

- [x] Qdrant 6333/6334 mapped to `mediflow-qdrant`, identity proven by collection directories
- [x] Elasticsearch 9200 mapped to `mediflow-elasticsearch`, identity proven by node name = container ID
- [x] Protected PostgreSQL 5543 mapped to `mediflow-phase12-test-pg`, with system identifier
- [x] Active development PostgreSQL 5545 mapped to `mediflow-recovery-20261102`, with system identifier
- [x] Every other PostgreSQL listener (5432, 5433, 5434, 5544, 5546, 5547, 5558, 5560) mapped
- [x] Port 5432 shadowing by native PostgreSQL 17 proven from that server's own log
- [x] Volumes and dependents documented
- [x] Compose behavior analyzed via config hashes, without starting anything
- [x] Safe startup procedure written
- [ ] Ownership of `mediflow-test-pg`, `mediflow-postgres-app`, `mediflow-postgres-test`, and dangling volume `9b2b7b33…`: **unresolved, recorded**. These are not ports R4 requires

## R1: protect 5543 (weight 30%), **Verified complete**

- [x] Every URL consumer and execution boundary traced
- [x] Bypass paths identified: query-string `port`/`host`, `PGPORT`, multi-host lists, keyword DSN, `service`
- [x] Central guard `app/db/safety.py` implemented, typed, documented, using libpq parsing
- [x] Wired into the pytest `pytest_configure` hook and `_apply_schema`, Alembic online migrations, and `GraphRuntime.create`
- [x] 28 isolated tests, including subprocess reproductions for conftest and Alembic with fake credentials
- [x] Plain `pytest` against the real `.env.test` refused with exit 4
- [x] Legitimate paths still work: `phase12_e2e` guard tests, conftest import, safe-URL `GraphRuntime.create`, and the 1,284 pre-existing offline tests
- [x] Operator note written (`DATABASE_SAFETY_REPORT.md`)
- [x] 5543 unchanged: same catalog MD5, 0 tuple writes
- [ ] Follow-up, Stage 2: point `backend/.env.test` at a disposable database (R5/R13)

## R2: Next.js upgrade (weight 30%), **Implemented and verified. The authenticated browser flows were closed in Stage 2 (R6).**

- [x] Installed versions and compatibility captured
- [x] Advisory researched at the source Next uses. Target 16.4.6 chosen
- [x] **User approval obtained** (16.4.3 → 16.4.6)
- [x] Rollback copy saved with SHA-256 hashes
- [x] `next` and `eslint-config-next` upgraded. The lockfile changed only the Next family
- [x] `tsc --noEmit` passes
- [x] ESLint passes
- [x] Vitest: 209 passed, 1 skipped (same as before)
- [x] First-invocation `next build` exits 0 with no security fatal
- [x] Production dependencies: 0 advisories
- [x] Browser: startup, login render, unauthenticated redirect, transport-failure alert, protected API 401
- [x] Valid login, session, post-login navigation, logout, API connectivity and the bad-credentials 401. Closed in Stage 2 (R6) against disposable DB 5561. Open follow-up: the login page ignores `?from=` (`R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md`, F1)
- [ ] Follow-up, needs separate approval: dev-only `minimatch` advisory GHSA-g3hv-75wg-m249 via `typescript-eslint`

## R3: commit boundary (weight 20%), **Verified complete**

- [x] Read-only inspection of branch, HEAD, modified, deleted, untracked, ignored and staged files
- [x] Every change classified into categories A–G
- [x] Secret scan: no literal local secret in any candidate file. Two benign pattern hits explained
- [x] Raw model output and quota records identified under `audit/` and excluded
- [x] `.gitignore` additions applied in commit 1, plus the two rendered PDFs
- [x] Eight-slice commit plan, ordered so that every commit imports, with verification steps
- [x] **User approval obtained** (12:19), including the SonarQube slice and the prior audit reports
- [x] Eight local commits, `bc3ed75` through commit 8. Each staged tree was exported and tested, and each staged set re-scanned for secrets (`GIT_CHANGE_AUDIT.md`, "Execution record")
- [x] `git status` clean apart from ignored paths. No file removed, and nothing reset, stashed, amended or pushed
- [x] Follow-up fixes (approved 12:38), committed as a ninth commit: untrack `frontend/next-env.d.ts` (S1-06) and bind SonarQube to `127.0.0.1` (S1-10)
- [x] Push of `master` to `origin` approved at 12:38 (normal push, no force)

## Regression and documentation

- [x] Backend offline suite, Ruff, Pylint, and app import
- [x] Frontend type-check, lint, tests, and build
- [x] Infrastructure unchanged (I1–I8 in `STAGE1_TEST_RESULTS.md`)
- [x] Seven Stage 1 reports written
- [x] `PROJECT_ROADMAP.md` R1–R4 statuses and `ERROR_AND_BUG_REPORT.md` statuses updated
- [x] Executive summary PDF (`STAGE1_EXECUTIVE_SUMMARY.pdf`)

## Completion

| Task | Weight | Verified ratio | Contribution |
|---|---:|---:|---:|
| R1 | 30% | 1.00 | 30.0% |
| R2 | 30% | 0.85 | 25.5% |
| R3 | 20% | 1.00 | 20.0% |
| R4 | 20% | 1.00 | 20.0% |
| **Stage 1** | 100% | | **95.5%** |

**Remaining: 4.5%**, all of it R2's authenticated browser flows, which wait on Stage 2 R5. Stage 2 has not started and waits for the user's confirmation. The weights are unchanged. The ratios are justified in `STAGE1_CRITICAL_BLOCKERS_REPORT.md`.
