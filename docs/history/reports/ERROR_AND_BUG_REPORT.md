# MediFlow issue status — 19 November 2026

- **E-11 / R18, P1, confirmed open.** Read-only GET to loopback 9200 returned HTTP 200 without credentials. The older service still permits anonymous access. The source restrictions and authenticated disposable stack do not change the running shared deployment. Remediation and retest: verified backup/restore, coordinated TLS and scoped credential rollout, then validation of anonymous rejection, trusted client access and retained data.
- **E-04 / R15, P1, open acceptance failure.** The preserved benchmark recorded 178 generated and 45 failed and did not pass. Offline grounding improved in R9; a new unchanged-threshold live result is still required. The failure applies to the benchmark that was run.
- **E-05/E-08 / R16, P1, release evidence gap.** Application Dockerfiles and CI now exist. The current CI workflow is untracked in this checkout and hosted history had no matching run. Required checks are enabled. Verify on the exact reviewed PR head after publication.
- **E-06 and E-14, remediated within scope.** R7 verified the approved action UI and dispatcher. The graph mock remains outside the side-effect path. R8 implemented explicit interview transfer.
- **E-07, remediated.** R11 records dummy-hash authentication and its guarded check. **E-09, remediated.** Ruff formatting passed across 468 files.
- **Stage 4 initial ordinary-conftest failure, harness limitations.** Preserved result was 15 failures and 2,567 passes. Missing evidence/guarded fixtures, cleanup preflight and the concurrency harness explain the documented failures. Focused guarded regressions and corrected offline cases passed. No broad ordinary-conftest rerun is credited.
- **P3 tooling warnings.** Fresh Vitest warned about future native loading of the ESM-config-as-CommonJS file. Backend tests emitted Starlette/AnyIO and pytest plugin warnings. Current exits were green.

## Historical issue ledger — 17 November 2026

Original reproductions and contemporaneous status follow.


# Error and bug report

Date: 17 November 2026. Status values: Confirmed, Hypothesis, or Not reproduced.

Severity: P0 critical, P1 high, P2 medium, P3 low.

## Confirmed issues

| ID | Error | Component | Severity | Root cause | Impact | Recommended fix | Status |
|---|---|---|---|---|---|---|---|
| E-01 | `next build` exits 1 with `SecurityFatalError` on the first invocation. `next dev` exited 1 after serving `/login` | `frontend/package.json` Next.js 16.4.3 | P1 | The installed Next.js version is rejected by the framework security gate. The advisory bulletin was not retrieved because `npm audit` did not finish | Production builds and the dev server can stop. Exploitability inside this app was not demonstrated | Upgrade Next.js and `eslint-config-next` together, then rerun typecheck, tests, and build | Fixed 17 Nov: 16.4.6, first build exits 0 (Stage 1 R2) |
| E-02 | `public` on `127.0.0.1:5543/mediflow_test` has `alembic_version` and checkpoint tables only | Protected Phase 12 database | P1 | Clinical tables are absent. Alembic still reports head `5a1f8c3b7d29`, so version metadata and schema contents disagree | Guarded clinical acceptance cannot run against this database as a full application schema | Treat 5543 as checkpoint evidence only. Do not invent tables. Restore or use the documented isolated acceptance database on 5560 after confirming its identity | Confirmed by read-only catalog query |
| E-03 | `backend/tests/conftest.py` `_apply_schema` calls `create_all` and `drop_all` on `TEST_DATABASE_URL` | Test harness | P1 | `.env.test` points at the live 5543 database. The fixture was written for a disposable database | A normal pytest session would create and then drop objects on protected storage | Point tests at a disposable database, or keep using `--noconftest` and `phase12_e2e.run`. Do not run plain pytest while 5543 is the configured URL | Fixed 17 Nov: plain pytest now exits 4 before collection (Stage 1 R1, `app/db/safety.py`). No drop occurred |
| E-04 | Live-model acceptance is ungranted | Evaluation and `app/llm` | P1 | The preserved Groq benchmark ended at 178 generated and 45 failed, with `benchmark_pass_claim=false`. One later pilot case passed its gate and still lost a required fact | Current grounding quality is not an accepted baseline | Keep the failed run. Fix fact preservation and conflict disclosure offline, then run a new source-pinned benchmark. Do not lower thresholds | Confirmed from the 16 November records. Not re-executed today |
| E-05 | HEAD `7304737` does not contain the current application | Git | P1 | About 160 tracked files are modified and hundreds of product files are untracked | A clone of `master` is not the system that was audited | Review and commit in coherent slices after tests. Do not commit `.env` | Confirmed by `git status` and `git log` |
| E-06 | Workflow side effects are split | `backend/app/orchestration/graph.py` and frontend | P1 | `GraphFactory` still defaults to `MockWorkflowActionService`. No frontend caller posts to the action execution API | Approving a graph does not create the follow-up the action API can create. Operators must know an OpenAPI path that has no screen | Either keep the split and document it in the UI, or call the authorized dispatcher from a reviewed screen. Do not silently execute from the mock node | Confirmed by reading `graph.py` and frontend imports |
| E-07 | Unknown-email login skips bcrypt | `backend/app/services/auth_service.py` `authenticate` | P2 | `user is None or not verify_password(...)` short-circuits | Response timing can show whether an email is registered | Verify against a dummy hash when the user is missing, and cover it with a timing-insensitive test | Confirmed by reading the branch. Not timed |
| E-08 | No CI and no application image | Repository root | P2 | There is no `.github` workflow and no application Dockerfile. Compose only starts data services | Builds and migrations are manual. The security gate has no pipeline to fail closed | Add a pipeline that runs the offline commands from `TEST_EXECUTION_REPORT.md` and refuses plain pytest against 5543 | Confirmed |
| E-09 | Ruff format fails one file | `backend/phase12_e2e/rebuild_synthetic.py` | P3 | The file is not formatted to the repo Ruff settings | `ruff format --check` is not clean | Format that file and rerun the check | Confirmed, exit 1 |
| E-10 | Two status badge components | `frontend/components/StatusBadge.tsx` and `frontend/components/ui/StatusBadge.tsx` | P3 | Newer shell pages import `ui/StatusBadge`. Billing, counselling, medications, appointments, and audit import the older module | Visual and behavior drift between sections | Keep one component and point every import at it | Confirmed by import search |
| E-11 | Elasticsearch security is disabled in Compose | `docker-compose.yml` | P2 | `xpack.security.enabled` is false, and the example Postgres password is `change-me` | Safe only as a local single-user stack. Unsafe if the ports are reachable by others | Keep it local, or turn security on and replace default credentials before any shared deployment | Confirmed in the file. The live cluster was yellow and answered without credentials |
| E-12 | Docker CLI cannot see the engine that appears to be serving data | Local workstation | P2 | `dockerDesktopLinuxEngine` pipe is missing, while Qdrant, Elasticsearch, and Postgres are listening | The operator cannot reliably stop, inspect, or upgrade those services with the documented Compose commands | Identify the actual process or VM before restarting anything. Do not compose-up a second copy onto the same ports | Not reproduced 17 Nov: CLI reaches context `desktop-linux`. Ownership mapped in `INFRASTRUCTURE_PORT_OWNERSHIP.md` |
| E-13 | Dev and build servers stop on the Next.js advisory | Frontend toolchain | P1 | Same cause as E-01. The first dev process died after `GET /login` 200 | A demo can die mid-rehearsal | Upgrade, then repeat the browser pass | Fixed 17 Nov (Stage 1 R2). Unauthenticated browser pass repeated |
| E-14 | Interview completion is not encounter intake | Patient intake flow | P2 | Documented in `docs/phase-12-closeout.md` and still true in the product boundary | A completed interview does not by itself create the intake the documentation agent reads | Make the transfer explicit in the UI, which the closeout already requires, or implement a tested link | Confirmed as a designed gap, not re-clicked |
| E-15 | No password reset, MFA, or SSO | Auth | P2 | Registration, login, and `provision_admin` are the account surface. Roles are `doctor` and `admin` | Account recovery is an operator action. The draft PRGD also mentions SSO, MFA, and a conflicting extra role | Keep the two-role academic scope explicit. Add reset only if that scope is accepted | Confirmed by `UserRole` and auth routes |
| E-16 | Recovery data cannot demonstrate the full workflow | `mediflow_recovery` | P2 | Row counts are near zero and public checkpoints are empty | Even a careful API start would not show a completed AI document without new synthetic data | Seed a disposable database, not the protected one | Confirmed by counts |

## Not a product failure

| ID | Observation | Why it is not a defect |
|---|---|---|
| E-17 | Three acceptance tests errored in the first pytest invocation | The command omitted `-p phase12_e2e.fixtures`. The same file passed 14 tests with that plugin |
| E-18 | Login showed "sign-in service could not be reached" | Port 8000 was closed on purpose. The UI handled it |
| E-19 | `indexed_vectors_count` was 0 while Qdrant reported 43 points and status green | Small collections can search without a built HNSW index. Retrieval quality was not measured |

## Not tested, so not closed

| Item | Why it remains open |
|---|---|
| Authenticated CRUD | API not started |
| Checkpoint durability | Would call `PostgresSaver.setup` |
| npm advisory details | `npm audit` produced no report |
| Pylint score | Not run |
| Live model quality | No provider call |
| Browser pages behind login | No session |

## Reproduction for the items that were executed

1. E-01: from `frontend`, run `npm.cmd run build` on a fresh Next.js security check. The first run in this session compiled and then exited 1. A retry exited 0. Preserve both outcomes.
2. E-09: from `backend`, run `.venv\Scripts\ruff.exe format --check .`
3. E-02: read `information_schema.tables` on 5543 as a read-only session. Do not create tables.
4. E-07: read `AuthService.authenticate`. An unknown user never reaches `verify_password` because `or` short-circuits.
5. E-06: read `GraphFactory.__init__` in `backend/app/orchestration/graph.py`. The default action service is `MockWorkflowActionService`.
