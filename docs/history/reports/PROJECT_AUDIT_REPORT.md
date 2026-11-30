# MediFlow project audit — 19 November 2026

**Release decision: NO.** The Phase 12 academic product is estimated at **95% implemented, 76% E2E verified and 45% production ready**. Functional pending is 5 percentage points on the rubric. Stage 4 alone is **87.26% verified**, with hosted CI and the shared Elasticsearch rollout open. These are rubric scores rather than schedule estimates. Confidence is medium.

The baseline is `master` at `e9726a6`, aligned with the locally known `origin/master`, plus 21 modified and 24 untracked non-ignored paths. Before this report update, Git listed 765 tracked and 794 tracked or untracked non-ignored paths. See the file matrix for coverage limits. The release blockers are the shared search service accepting anonymous requests (one confirmed P1), the outstanding live-provider acceptance gate (one P1), and the unpublished hosted CI workflow (one P1). No P0 was confirmed within the evidence reviewed.

**Stack and current health.** Next.js 16.4.6 and React 19.2.8, Python 3.12.2 and FastAPI, SQLAlchemy/Alembic and PostgreSQL, LangGraph checkpoints, Qdrant and Elasticsearch, and an OpenAI-compatible provider path. Local TypeScript, ESLint, Vitest, Ruff and guarded offline pytest passed. The disposable Docker frontend, API and database ran together. Prior browser/API evidence shows clinical document finalization with synthetic records and a fake LLM. Current and historical test scopes are in the [execution report](TEST_EXECUTION_REPORT.md).

**What changed.** Since the 17 November baseline (`7304737`), Git reports 372 changed paths through the current HEAD. Stage 1 added the protected DB guard and upgraded Next.js. Stage 2 exercised safe startup and synthetic finalization, added explicit interview transfer and reviewed action dispatch, and strengthened grounding. Stage 3 added dummy-hash authentication, workflow durability and guarded acceptance. The local Stage 4 diff adds CI, containers, startup secret validation, authenticated search and readiness/metrics operations. Git establishes changes and sequence; attributing individual changes to a specific agent would require provenance beyond the repository.

**Partial or missing release work.** The graph action node remains a mock by design. Real side effects go through the separate approved action path. An unchanged-threshold live benchmark has yet to pass. Hosted CI evidence, a shared-search restore rehearsal, aggregated monitoring and a release-environment rehearsal remain open. The draft PRGD's expanded roles, SSO/MFA and other draft requirements remain outside the scored Phase 12 scope.

See [score and feature tracker](PROJECT_COMPLETION_TRACKER.md), [current defects](ERROR_AND_BUG_REPORT.md), [release steps](PROJECT_ROADMAP.md), [architecture](ARCHITECTURE.md), and [Stage 4 criterion evidence](STAGE4_REMEDIATION_TRACKER.md).

## Historical baseline — 17 November 2026

The original audit below records the earlier checkout and test session. This update supersedes its point-in-time conclusions.


# MediFlow project audit

Audit date: 17 November 2026. Repository: `C:\Users\USER\Downloads\Mediflow`. Git HEAD: `7304737` (`chore: shorten pylint guard comments on RBAC-protected list routes`), branch `master`, even with `origin/master`. The running system is the uncommitted working tree, not that commit.

This audit did not modify application source, schemas, quotas, or provider configuration. It did not make an LLM call.

## Executive summary

MediFlow is a Next.js and FastAPI modular monolith for a human-reviewed clinical documentation workflow. The Phase 12 academic feature set is largely implemented: authentication, clinical records, billing and counselling extensions, LangGraph orchestration, hybrid retrieval, grounded documentation, an evaluation harness, and a role-aware frontend.

It is not production-ready. The committed snapshot is from 30 September 2026 and does not contain the current system. The API was not started, because normal startup initializes LangGraph checkpoint storage. The protected test database is listening and no longer holds clinical tables. A full live-model benchmark previously finished with acceptance failed, and that verdict was not replaced. Next.js 16.4.3 trips the framework's own security gate.

Three scores, defined in `PROJECT_COMPLETION_TRACKER.md`:

| Score | Result |
|---|---:|
| Functional implementation | 76.5% |
| Verified end-to-end completion | 31.7% |
| Production readiness | 30.2% |

Release decision: **no**.

## Current architecture

See `ARCHITECTURE.md`. Short form: the browser talks to Next.js route handlers, which attach an httpOnly JWT and call FastAPI. PostgreSQL holds clinical rows and LangGraph checkpoints. Qdrant and Elasticsearch hold a 43-item synthetic knowledge corpus. Documentation and knowledge agents call an OpenAI-compatible client, currently configured for Groq `openai/gpt-oss-120b`, with live flags off. A separate action API writes appointments, tasks, and communication drafts after approval. The graph node for that step is still a mock.

## Technology stack

Python 3.12.2, FastAPI, SQLAlchemy, Alembic, PostgreSQL 16.15, LangGraph, Qdrant client 1.19, Elasticsearch client 8.19, sentence-transformers, MCP 1.x, Next.js 16.4.3, React 19.2.8, Vitest, Ruff, pytest. Node 22.19.0. No application container image and no CI configuration.

## Repository investigation

Excluding `.git`, virtual environments, `node_modules`, caches, and build output, 3,231 files were inventoried. Backend application Python: 287. Backend tests: 132. Frontend TypeScript: 165. Alembic revisions: 19. Documentation files: 26. Endpoint decorators: 87. Frontend pages: 31. Frontend route handlers: 48.

The working tree has about 160 modified tracked files, 2 deletions, and 946 untracked files. Most untracked files are prior audit evidence. Untracked product code includes traffic controls, grounding modules, the Phase 12 runner, security tests, and the newer frontend shell.

`frontend/app/dashboard/logout-button.tsx` and `role-actions.tsx` are deleted. Their replacements are `frontend/components/layout/LogoutButton.tsx` and the shared sidebar. Two `StatusBadge` components are both still imported.

The `audit/2026-11-16/mf06-remediation/frozen-source` tree is an evidence archive. It is not the package the application imports.

## What was executed

| Check | Result |
|---|---|
| Frontend `tsc --noEmit` | Pass |
| Frontend ESLint | Pass |
| Vitest | 209 passed, 1 skipped |
| `next build` | First invocation stopped with `SecurityFatalError`. Retry exited 0 |
| Browser | Login rendered. Sign-in with the API down showed the transport alert. `/dashboard` without a cookie redirected to `/login?from=/dashboard` |
| Ruff check | Pass |
| Ruff format | 450 formatted, `phase12_e2e/rebuild_synthetic.py` would be reformatted |
| `pip check` | No broken requirements |
| Offline pytest | 1,295 passed, 1 deselected, 3 fixture errors |
| Acceptance guards with the documented plugin | 14 passed, including the 3 that errored without the plugin |
| Qdrant `/readyz` and collection | HTTP 200, 43 points, status green |
| Elasticsearch cluster and count | HTTP 200, yellow, 43 documents |
| Read-only schema probe | 5545 `mediflow_recovery` at Alembic `5a1f8c3b7d29`, 27 public tables. 5543 `mediflow_test` at the same head, clinical tables absent |
| npm audit | Started, produced an empty file, and was stopped |
| API process, authenticated CRUD, guarded connected suites, live model | Not run |

Details are in `TEST_EXECUTION_REPORT.md`.

## Functional findings

Implemented and backed by passing offline tests: password byte limit, JWT configuration checks, validation redaction, billing policy, traffic-control units, documentation grounding, citation checks, evaluation baseline loading, and the acceptance storage guard.

Implemented in code and schema, not exercised through the API this session: patients, encounters, manual intake, documents, appointments, medications, files, invoices, counselling, pre-visit summaries, proposals, and audit reads. The recovery database contains 2 users, 2 patients, 1 encounter, 1 intake record, and 4 audit events. Documents, appointments, proposals, invoices, and checkpoints are empty there.

Known product gaps that are still in the code:

- Interview completion does not create the encounter intake record. The closeout guide says that transfer is a separate administrative step.
- Approving a workflow saves a draft. A person still submits and finalizes the document.
- The graph's action node returns mock content. The real action API has no dedicated execution screen.
- Public registration creates doctors only. Administrators are provisioned by a local command. There is no password reset, MFA, or SSO.

## Frontend

The shell, navigation, and dashboard are wired to backend list endpoints, not to hardcoded charts. Login validation is HTML `required` plus a client error path that was observed in the browser. Protected routes depend on a cookie check in `proxy.ts` and a backend `/users/me` call in the dashboard layout. The production build generated the App Router table, including a static `/login` and dynamic dashboard pages.

Browser coverage stopped at login and the unauthenticated redirect. Authenticated pages were not clicked because the API was not started. The dev server was also interrupted once by the Next.js security gate after the first login page had already rendered.

## Backend

Routes are thin and delegate to services. Idempotency, optimistic document versions, and encounter scoping are implemented in services and repositories. Health is split into `/api/v1/health` (liveness) and `/api/v1/ready` (usage-control readiness). Traffic limits and provider quotas exist in `app/core/traffic.py` and `app/usage_controls.py`. This session did not send a rate-limited request.

`authenticate` still returns before password verification when the email is unknown. That is a user-enumeration timing gap. The password policy itself rejects inputs above 72 UTF-8 bytes before bcrypt, and those unit tests passed.

## Database

Both databases report PostgreSQL 16.15 and Alembic `5a1f8c3b7d29`. Only the recovery database has the clinical schema. The protected database retains checkpoint schemas (`public`, `phase12_contract_full`, `phase12_contract_baseline`, `phase12_contract_focused`) and no clinical tables. No migration was applied. No row was written.

Ordinary pytest is unsafe while `.env.test` points at port 5543. `tests/conftest.py` calls `create_all` and `drop_all` on that URL.

## AI and retrieval

Default dataset version is 1.4.0. Assertion lexicon is 1.2.0. A baseline file `mediflow_ai_eval-1.4.0.json` is present; the 21 October audit had recorded it missing. Candidate dataset 1.5.0 is an unpromoted authoring module.

The historical Groq run of 4–16 November remains 178 generated outputs, 45 execution failures, and acceptance failed. A single approved pilot case on 16 November passed its mandatory gate and kept two informational failures. This audit did not repeat either run. Readiness stays false because two older provider leases are unresolved, according to the project's own 16 November record.

Qdrant and Elasticsearch answered and both hold 43 knowledge items. A retrieval query was not issued, so relevance is not claimed.

## Security

Confirmed in code or by the framework gate:

- Next.js 16.4.3 is flagged by `next build` and by the dev server.
- Elasticsearch security is off in Compose, and the example database password is `change-me`.
- JWT placeholder rejection applies to staging and production only.
- The session cookie is httpOnly and SameSite=Lax, and `secure` follows `NODE_ENV`.
- Login timing differs for unknown emails.
- A provider key is present in the local environment and was not printed. Live test flags are false.

Not established: a working dependency advisory scan, an authentication bypass, or injection in the SQLAlchemy queries that were sampled. No secrets were found in the tracked examples beyond the documented development placeholders.

## Test results

The database-free backend selection passed 1,295 tests in 288 seconds, with one database-only case deselected on purpose. Three acceptance-guard tests errored only because that invocation omitted `-p phase12_e2e.fixtures`. Re-running that file with the plugin passed 14 tests. Frontend tests passed 209 and skipped the connected transport file because `MF25_CONNECTED` was unset.

Connected, security, and regression suites in `phase12_e2e.run` were not started.

## Critical problems

There is no confirmed active data-loss incident. The highest risks are the pytest schema fixture against the live protected database, the missing clinical schema on that database, the unpublished working tree, the open live-model acceptance, the Next.js advisory, and the lack of a safe way to boot the API without checkpoint setup.

The full list is `ERROR_AND_BUG_REPORT.md`.

## Production readiness

Not ready. Missing or unverified: CI, an application image, a production configuration that is separate from the local recovery database, external metrics, a restore drill executed this session, authenticated browser rehearsal, and an accepted current-model benchmark. The project's own closeout guide already says academic acceptance is not a healthcare deployment certification. This audit agrees.
