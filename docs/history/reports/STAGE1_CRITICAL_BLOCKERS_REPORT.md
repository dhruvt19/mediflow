# Stage 1: critical blockers report

Date: 17 November 2026, 11:35–12:40 IST (R3 commits 12:19–12:40). Scope: roadmap tasks R1–R4 from `PROJECT_ROADMAP.md`. Companion reports: `INFRASTRUCTURE_PORT_OWNERSHIP.md` (R4), `DATABASE_SAFETY_REPORT.md` (R1), `NEXTJS_UPGRADE_REPORT.md` (R2), `GIT_CHANGE_AUDIT.md` (R3), `STAGE1_TEST_RESULTS.md`, `STAGE1_REMEDIATION_TRACKER.md`, and `STAGE1_EXECUTIVE_SUMMARY.pdf`.

## Outcome

**Stage 1 is 95.5% complete (verified), with 4.5% remaining.**

- R1, R3 and R4 are verified complete. R3's eight commits were made locally after approval and have not been pushed.
- R2 is implemented and verified, except for the authenticated browser flows. Those are blocked until an API can run on a disposable database (Stage 2 R5, which waits for the user's confirmation).

Port 5543 was never written to. No container, volume, or unfamiliar process was created or terminated.

## Approvals obtained during the session

| Decision | Answer |
|---|---|
| R2: upgrade `next` and `eslint-config-next` 16.4.3 → 16.4.6 | Approved |
| Stop the previous session's `next dev` on port 3000 (PIDs 30444 and 31496) | Approved |
| R3: create local commits | Plan only at first. **The eight-commit plan was approved at 12:19 and executed.** No push |
| Stage 2 | Not to start until the user confirms |

## Execution order followed

Baseline → R4 (read-only) → R1 → R2 (after approval) → R3 → regression → documentation. No Compose command that can create or restart services was run. The only Compose commands were `ps` and `config --hash`.

## Changes since the prior audit (this morning)

| Prior statement | Current state |
|---|---|
| E-12: "Docker CLI cannot see the engine" | No longer true. The CLI reaches Docker Desktop through context `desktop-linux`. `docker ps` lists 14 containers |
| E-01/E-13: first `next build` fails with `SecurityFatalError` | Root cause identified (the Next 16.4 agent-upgrade gate plus GHSA-mfr8-8qww-v76h). **Fixed by the upgrade.** The first build now passes |
| E-03: plain pytest would run `create_all`/`drop_all` on 5543 | **Fixed.** Plain pytest now exits 4 before collection |
| `npm audit` produced an empty file | It completed this time. Production: 0 advisories after the upgrade. Dev toolchain: 1 pre-existing advisory |
| Port 5432 was not discussed | **New finding.** A native Windows PostgreSQL 17 service owns host 5432 and shadows the Compose database |
| 5543 described as the protected test database | Confirmed, and 5547 identified as a physical copy of the same cluster |
| About 160 modified and 946 untracked files | 162 modified (+2 from R1), 2 deleted, 973 untracked when classified |
| A dev server was mentioned as interrupted | A prior-session `next dev` was still running on 3000. It was stopped with approval |

## R4: service ownership. **Verified complete**

Every required port is mapped to a container or process, with identity evidence beyond the port number:

- **Qdrant** 6333/6334: `mediflow-qdrant`. Its collections match the container's storage directories.
- **Elasticsearch** 9200: `mediflow-elasticsearch`. Its node name equals the container ID.
- **Protected PostgreSQL** 127.0.0.1:5543: `mediflow-phase12-test-pg`, system identifier `7693454037125210146`.
- **Active development PostgreSQL** 127.0.0.1:5545: `mediflow-recovery-20261102`, system identifier `7703449829303410722`. It is the `DATABASE_URL` in `backend/.env`.
- **Host 5432**: native Windows `postgresql-x64-17`, not the Compose `db` container. This was proven from PostgreSQL 17's own log.
- **No safe test database** is currently configured.

Compose config hashes equal those on the running containers, so `docker compose up -d` is a no-op today. Environment overrides or file edits would recreate containers. `down -v` would delete the knowledge indexes. The safe startup procedure and the unresolved items (three unlabeled containers and one dangling volume) are in `INFRASTRUCTURE_PORT_OWNERSHIP.md`.

## R1: protect port 5543. **Verified complete**

The root cause was that three execution boundaries trusted whatever URL configuration produced: the pytest schema lifecycle, online Alembic, and `GraphRuntime.create` (which calls `PostgresSaver.setup()`). `.env.test` routes pytest to 5543.

The fix is a central guard, `backend/app/db/safety.py`. It parses the target with libpq's own parser, so query-string `port`/`host` overrides and `PG*` fallbacks are honored, and it refuses any target on port 5543 before a connection exists. It is wired into `tests/conftest.py` (`pytest_configure` and `_apply_schema`), `alembic/env.py` (online mode), and `app/orchestration/runtime.py` (`GraphRuntime.create`). The general `SessionLocal` engine is deliberately not guarded, because the approved `phase12_e2e` harness uses it on 5543.

Verification:

- 28 new isolated tests pass.
- The real plain `pytest` against `.env.test` exits 4 with an actionable, credential-free message.
- The `phase12_e2e` guard tests still pass (14).
- The 1,284 pre-existing database-free tests still pass.
- 5543's catalog MD5 and write counters are unchanged.

Details are in `DATABASE_SAFETY_REPORT.md`.

## R2: Next.js upgrade. **Implemented; verified except authenticated browser flows**

`next` and `eslint-config-next` went from 16.4.3 to 16.4.6. That is a patch release in the same minor line, approved by the user and pinned exact. Only the Next package family changed in the lockfile, and no source or configuration migration was needed.

Results:

- `tsc` passes, ESLint is clean, and Vitest passes 209 with 1 skipped (as before).
- The first-invocation `next build` exits 0 with no security gate.
- Production dependencies have 0 advisories.
- Browser checks on the production build pass: startup, login render, unauthenticated redirect, transport-failure alert, and protected API 401.

The authenticated half of the browser check (valid login, session, navigation, logout) was **BLOCKED** at the end of Stage 1. It needed an API on a disposable database (Stage 2 R5). No mock was substituted. **Update, Stage 2 (2026-11-17):** it now passes against disposable DB 5561. See `R6_SYNTHETIC_E2E_WORKFLOW_REPORT.md`. The one open gap is that the login page ignores `?from=`.

## R3: commit boundary. **Verified complete**

Every change was classified. The secret scan found no real local secret in any candidate file. Raw model output and provider quota records sit under `audit/` (814 files, about 145 MB) and are now ignored, along with the generated reports and PDFs.

After approval, the plan was executed as eight local commits on `master` (`bc3ed75` … commit 8). Each staged tree was exported and checked before committing:

- the R1 tests at commit 2;
- app imports at commit 3;
- the database-free suites at commit 4;
- type-check and Vitest at commit 5.

Each staged set was also re-scanned for the real local secret values. `git status` is clean apart from ignored paths. Nothing was pushed. Details, including the four departures from the plan, are in `GIT_CHANGE_AUDIT.md` under "Execution record".

## Errors discovered

| ID | Error | Severity | Root cause | Status |
|---|---|---|---|---|
| S1-01 | Host `localhost`/`127.0.0.1`/`::1` port 5432 reaches native PostgreSQL 17, not the Compose `db` container | P2 | Windows service `postgresql-x64-17` (automatic start) binds 5432 alongside Docker's relay | Open. Operator decision: remap `POSTGRES_PORT` or stop the native service. It fails closed today, because PostgreSQL 17 has no `mediflow` role |
| S1-02 | URL guards based on `make_url().port` can be bypassed with `?port=`/`?host=` | P2 (design hazard) | libpq and SQLAlchemy's psycopg dialect let query parameters override the URL authority | **Mitigated.** The new guard uses libpq parsing. The existing `phase12_e2e` allow-lists are not exploitable, because `routed_url` replaces the query before connecting |
| S1-03 | `SecurityFatalError` on the first build and dev run (prior E-01/E-13) | P1 | The Next 16.4 agent-upgrade gate and GHSA-mfr8-8qww-v76h on 16.4.3 | **Fixed** by 16.4.6 |
| S1-04 | Plain pytest could run DDL on 5543 (prior E-03) | P1 | `.env.test` → 5543, plus an unguarded `create_all`/`drop_all` and `setup()` | **Fixed** by the R1 guard |
| S1-05 | Dev-only `minimatch` DoS advisory GHSA-g3hv-75wg-m249 | P3 (moderate, dev only) | `@typescript-eslint/typescript-estree` → `minimatch <11.0.1` | Open. Needs a separate approval to move `typescript-eslint` |
| S1-06 | `frontend/next-env.d.ts` keeps showing as modified | P3 | Next rewrites it differently for `dev` and `build`. It is tracked | **Fixed** (approved 12:38). Untracked and ignored. The file stays on disk and Next regenerates it. `tsc --noEmit` passes on a clean export without it |
| S1-07 | Three PostgreSQL containers and one volume have no owner in the repository | P3 | Created manually 26 Sep–5 Oct, with no labels and no references | Open and recorded. Left untouched |
| S1-08 | 5543 container has restart policy `no` | P3 | Created that way on 6 October | Open. After a Docker restart, run `docker start mediflow-phase12-test-pg`. Never recreate it |
| S1-09 | Compose `db` is at Alembic `f3b7c1a84e20`, behind head `5a1f8c3b7d29` | P3 (informational) | It is an older database that is also unreachable from the host (S1-01) | Open. Not used by any current configuration |
| S1-10 | The Compose `sonarqube` service has authentication disabled and publishes `${SONARQUBE_PORT:-9000}:9000` on all interfaces, contradicting its own "do not expose" comment | P2 if started on a shared network | The port mapping has no `127.0.0.1:` prefix | **Fixed** (approved 12:38). Now `127.0.0.1:${SONARQUBE_PORT:-9000}:9000`, confirmed with `docker compose config` (read-only). The service is not running and was not started |

## Stage 1 completion score

Weights are unchanged from the brief: R1 30%, R2 30%, R3 20%, R4 20%.

| Task | Final status | Ratio | Justification | Contribution |
|---|---|---:|---|---:|
| R1 | Verified complete | 1.00 | All six R1 acceptance criteria are met and evidenced | 30.0% |
| R2 | Implemented; authenticated browser flows blocked | 0.85 | Of seven criteria, five are fully met: approved upgrade, build, typecheck, lint and Vitest, no security-critical issue. Two are half met: "login browser verification" and "essential frontend functionality". The unauthenticated halves pass and the authenticated halves are blocked. (5 + 0.5 + 0.5) / 7 = 0.857, rounded down to 0.85 | 25.5% |
| R3 | Verified complete | 1.00 | All six criteria are met. The last one, a verified commit giving a clean tree with the audited code at HEAD, was met by the approved eight-commit execution. It was 0.75 before approval | 20.0% |
| R4 | Verified complete | 1.00 | All required ports are mapped with identity evidence. Both PostgreSQL instances are distinguished. Volumes, dependents and safe startup are documented. Nothing was started | 20.0% |

**Stage 1 completion: 95.5%. Remaining: 4.5%.** Verified complete tasks: 3 (R1, R3, R4). Fully blocked tasks: 0. One task has a blocked sub-criterion (R2).

The remaining uncertainty is in the R2 ratio alone. It reaches 1.00 once one authenticated browser pass succeeds on a disposable stack. That needs Stage 2 R5, not further engineering inside Stage 1.

## Remaining critical risks

1. **Remote copy.** The user approved pushing `master` at 12:38. Check `git status -sb` for the current remote state.
2. **No authenticated end-to-end rehearsal has been done.** The login, session and logout paths have not been exercised in a browser against a live API.
3. **The 5432 shadowing** can send `localhost:5432` defaults to the wrong server.
4. **The 5547 physical copy** of the protected cluster is not covered by the port guard.

## Can Stage 2 begin?

It can begin safely once the user confirms. It has not been started.

- R5 (start the API on a disposable database) depends only on R1 and R4, and both are verified. The guard will now refuse 5543 if the configuration is wrong.
- R6 (the synthetic browser walk) also needs R2, which is in place.
- R3 is done, so Stage 2 will exercise the reviewed, committed tree, as the roadmap intends.

## Production readiness impact

Stage 1 reduced operational risk. The most likely accidental data-destroying command, a plain `pytest`, is now refused. Builds and dev servers no longer stop on a framework security gate. Production dependencies carry no known advisories. Service ownership is documented well enough to avoid starting duplicates or deleting the indexes. It did **not** make the project production-ready. CI, an application image, an authenticated end-to-end rehearsal, an accepted live-model benchmark, Elasticsearch security, and a pushed remote copy of the committed code are all still missing. Those are Stages 2–4 of the roadmap.
