# MediFlow complete project status and pending work report

Audit date: **21 October 2026, Asia/Calcutta**. Project: `C:/Users/USER/Downloads/Mediflow`. Git HEAD: `73047372e6415cc93ef61cc71e97cede68c1c58e`, plus the current uncommitted working files. This is an assessment of the files currently on disk, not a claim about an unseen deployed environment.

## 1. Current conclusion and how much remains

**MediFlow has most of its core academic feature implementation. It is not yet ready to be declared fully delivered or production ready.** The next work is chiefly fixing concrete edge cases, completing cross-module journeys, restoring reliable integration verification, and producing current AI/deployment/UAT evidence.

For planning, my engineering estimate is **80–90% of core feature implementation complete**, and **70–80% of a scoped academic delivery complete**, leaving roughly **20–30% of academic delivery effort**. These ranges are judgment, not a calculation from a signed backlog, test pass percentage, or measured team velocity. A large test suite cannot provide an exact completion percentage.

That estimate assumes the accepted scope remains a two-role, synthetic-data, modular-monolith academic demonstration. Delivering every statement in the original PRGD would require substantially more work: SSO/MFA, independently deployable agents, monitoring dashboards, disaster recovery, broad browser/accessibility proof and large-concurrency targets are not established. The PRGD itself is marked Draft for Mentor Review and contains a four-role statement alongside a two-role table. A full-PRGD percentage would be misleading until these scope conflicts are resolved.

**Release decision today: verification incomplete.** Frontend production build and selected automated suites pass. The protected database and retrieval services are unavailable; the complete connected/security/backend regression therefore has no fresh result. A compatible default evaluation baseline is missing, and several newly reproduced auth/billing/retry defects remain unfixed.

## 2. What this audit did and did not do

Inspected repository structure, original PRGD text, current closeout/design/observability documents, Git changes, endpoint inventory, auth, frontend transport and mutation helpers, billing, startup lifecycle, record retrieval, orchestration, action handlers, evaluation versioning and persistence, and test configuration. Ran the available build/lint/type/test/dependency checks described below. Reproduced specific edge cases through actual source functions with isolated synthetic inputs.

No application feature fixes, schema migrations, data resets, commits, pushes, deployments, real clinical operations, or paid model calls were performed. Build-generated `next-env.d.ts` changes were restored to its pre-audit content. Only this report and external audit artifacts were added. The original requirement DOCX was read through OOXML text extraction; its layout was not assessed.

This is a broad evidence-based project audit, not a proof that every possible bug has been found. Database integration, deployed configuration, live model behavior and browser journeys need their own working environments. Missing implementation, confirmed defects, dependency advisories, old findings, design exclusions and unverified risks are explicitly distinguished below.

## 3. Project size and architecture

The pre-report inventory found **281 backend application Python files**, **101 top-level backend test modules**, **11 additional adversarial security test modules**, **86 backend decorated endpoint definitions**, **31 frontend page files**, **48 Next.js route handlers**, **6 frontend test files**, and **19 Alembic migration files**. These are file/definition counts, not production feature counts or test-case coverage measurements.

The architecture is a Next.js/React frontend proxying to a FastAPI modular backend. PostgreSQL stores clinical/application records and LangGraph checkpoints. Qdrant and Elasticsearch support hybrid retrieval; compact local embedding and reranking models supply semantic ranking. The provider adapter uses an OpenAI-compatible HTTP interface. Human review gates document persistence and finalization. A separate authorized deterministic action API creates operational resources; MCP read capabilities are in-process.

The snapshot contained **115 changed tracked files and 77 individual untracked files before this report**. These counts exclude ignored dependencies/data and should not be compared directly with default Git directory-summary counts. The September 30 HEAD does not contain all currently working features and hardening.

## 4. Fresh check results

- **Frontend TypeScript:** `npm.cmd run type-check` passed.
- **Frontend ESLint:** `npm.cmd run lint` passed.
- **Frontend component/unit tests:** `npm.cmd test -- --pool=threads --maxWorkers=2` passed **60 tests in 6 files**. Two invocations produced the same pass result; this is still 60 distinct tests, not 120.
- **Production frontend build:** `npm.cmd run build` passed with Next.js 16.3.4, including compilation, TypeScript and route generation. A successful build does not verify authenticated runtime data flow.
- **Backend Ruff lint:** `.venv/Scripts/ruff.exe check .` passed.
- **Backend formatting:** `.venv/Scripts/ruff.exe format --check .` passed; **415 files already formatted**. The older report's formatting failure is superseded.
- **Backend installed dependency consistency:** `python -m pip check` reported **No broken requirements found**. This is dependency resolution consistency, not a Python vulnerability scan.
- **Selected backend group A:** **299 passed**, including P0 unit checks, observability, LLM adapter, orchestration/action units, regeneration policy, RAG units, documentation, citation validation, redaction, fact assertion and instruction grounding.
- **Selected backend group B, corrected isolated invocation:** **817 passed; 3 database-dependent tests deselected**, covering evaluation durability/recovery, JWT, parenthetical/temporal/signed/compact/multi-value/numeric grounding and documentation trust boundaries. These are distinct from group A: **1,116 selected backend tests passed in total**.
- **Complete guarded backend regression:** **blocked before test execution** by `psycopg.errors.ConnectionTimeout` in the protected database preflight. It is neither a pass nor a set of failing feature assertions.
- **Fresh offline evaluation:** `python -m app.evaluation.cli evaluate all` passed its configured gate on **233 captured cases**, dataset **1.4.0**, assertion lexicon **1.2.0**; **0 gating failures and 54 informational findings**. It made no live model or live index calls.
- **Default offline regression comparison:** fails with **Baseline file not found: mediflow_ai_eval-1.4.0.json**. Only 1.0.0 and 1.1.0 baselines were found in the default baseline directory.
- **Fresh Pylint over backend app:** nonzero result with **78 diagnostics**: **30 warnings, 9 convention, 38 refactor and 1 error**. All individual diagnostics appear in the appendix. Most are maintainability/tooling findings; the single error is qualified below.
- **Fresh npm dependency audit:** **9 affected package entries: 1 critical and 8 high**. This includes transitive and development dependency chains, not nine proven app exploits. Details and applicability caveats appear below.

The first broad isolated group-B invocation was misconfigured: it omitted `PHASE12_EVIDENCE_DIR` and included three tests requiring DB fixtures while `--noconftest` was active. It reported 811 passes, six evidence-write failures and three missing-fixture setup errors. Those are preserved in the initial JUnit file, not hidden or called app defects. After setting the evidence directory and explicitly deselecting the three DB-only cases, all **817 runnable tests passed**. Those three tests remain integration verification debt.

The observed warnings were Starlette's deprecated AnyIO BlockingPortal alias, a Pydantic ineffective `repr=False` field-metadata warning, and Vite/Vitest's warning about ESM config loaded as CommonJS under the future native loader. They did not fail current tests.

## 5. Services and provider status right now

- Docker CLI could not connect to `dockerDesktopLinuxEngine`; no containers were started or volumes changed.
- Local TCP ports **3000 (frontend), 8000 (backend), 5543 (protected Phase-12 PostgreSQL), 6333 (Qdrant), 9200 (Elasticsearch), 9000 (optional Sonar)** were closed at the probe time.
- **5432 was open.** Its process/database identity was not validated. It was deliberately not used as a substitute for protected Phase-12 storage.
- Development settings resolve a **present nonblank provider credential** and select `OpenAICompatibleLlmClient`. The credential itself was never printed. `LLM_LIVE_TESTS` and `EVALUATION_LIVE` are false. This establishes configuration presence only: account access, balance, model support, provider availability and completion quality remain unverified.
- The expected protected environment is `127.0.0.1:5543/mediflow_test`, PostgreSQL 16.15, Alembic head `5a1f8c3b7d29`, checkpoint schema `phase12_contract_full`. These are documented required identities; they could not be checked against a running server today.

Do not use ordinary backend pytest, migrations, schema reset, or normal application checkpoint setup against the preserved Phase-12 storage. The guarded runner validates existing storage without creating/dropping it.

## 6. Capability by capability status

### Identity and access

**Implemented with gaps.** JWT, hashing, doctor/admin RBAC, scoped data access, trusted admin provisioning and active-user lookup. Long-password collision confirmed; rate limiting, SSO/MFA and full account administration remain.

### Patients and encounters

**Implemented.** Create/search/update patients; assigned-doctor encounters and explicit lifecycle states. Fresh database acceptance is blocked by the unavailable protected service.

### Manual intake and documents

**Implemented.** Structured encounter intake, document creation/editing, submit/finalize/reject/reopen and optimistic concurrency. Real browser rehearsal remains.

### Appointments

**Implemented.** Create/list/detail and status transitions; service overlap checks and a PostgreSQL exclusion constraint. External calendar and alternate-slot proposal are not established.

### Persistent orchestration

**Implemented.** LangGraph checkpoints, review interrupt/resume, bounded regeneration and revision records. Approval saves a draft; a later document action finalizes it.

### Records and patient history

**Implemented with bounded scope.** Encounter-scoped minimum-necessary retrieval; separate bounded patient history. No universal chart/file/medication aggregation into every AI prompt.

### Hybrid RAG

**Implemented; service unavailable today.** Qdrant semantic + Elasticsearch lexical retrieval, reciprocal-rank fusion, local embeddings, reranking and citations. Synthetic corpus scale and current live-service verification remain limits.

### Grounded AI documentation

**Implemented; live acceptance pending.** Structured provider adapter, fake boundary for deterministic tests, citations, patient-evidence checks, temporal/measurement/instruction controls and conservative insufficiency.

### Workflow actions

**Backend implemented; UI incomplete.** Real API executes deterministic appointments/tasks/communication drafts after authorization and approval checks; graph node remains mock; no dedicated execution UI.

### MCP

**Implemented in process.** Read capabilities through an authorization gateway with bounded results/timeouts. No external network gateway or independently deployed agents.

### Versioned evaluation

**Implemented with baseline gap.** 233-case default dataset 1.4.0, lexicon 1.2.0, safety/quality metrics, provenance, durable per-case evidence, resume and offline finalization. Default regression baseline missing.

### Patient interview

**Implemented; transfer gap.** Identification, demographic/symptom questioning, review, complete/decline/abandon and history. Completion does not automatically populate an encounter IntakeRecord.

### Pre-visit summaries and proposals

**Implemented.** Grounded summaries, immutable proposals and accept/modify/reject decisions. Decision acceptance does not execute treatment or downstream actions.

### Patient record extensions

**Implemented.** Medication history, file uploads/downloads/deletion, billing invoices/payments and counselling records. Prescribing, refunds, claims, scanning and automated follow-ups excluded.

### Audit and observability

**Implemented with operational gaps.** Append-only transactional mutation audit, correlation, privacy-conscious structured logs and process-local counters. Read-audit/export, exporter/dashboard and current comprehensive sweep incomplete.

### Release and handover

**Incomplete.** No verified current deployment, CI, restore drill, performance benchmark, accessibility/browser matrix or mentor UAT. Large changes remain outside HEAD.

## 7. Prioritized issue and pending-work register

This register contains **43 entries**: confirmed defects, verification blockers, control gaps, scope decisions and minor debt. Priority is remediation order, not CVSS. **P1** means address before claiming release acceptance or exposing the relevant flow; **P2** means important completion/hardening work; **P3** means lower-impact polish, limitations or tooling debt. A dependency's published critical severity does not establish a critical exploitable path in this application.

Entries overlap deliberately where one issue has different evidence or remediation work. Do not add these 43 entries to the 78 Pylint messages, 54 evaluation annotations, 9 npm entries or 560 historical Sonar findings and call that a count of distinct bugs.

### MF-01 P1 Next.js 16.3.4 has published advisories

**Classification:** Dependency advisory.

npm audit reports one critical package entry for next. The critical ImageResponse advisory applies to attacker-controlled SVG input; no next/og or ImageResponse usage was found in application source. The image-optimization SSRF advisory requires remotePatterns, which this configuration does not set. Installed-version exposure is confirmed; an exploitable app path is not established.

**Evidence:** frontend/package.json:16; frontend/next.config.mjs; npm-audit.json.

**Required follow-up:** Upgrade compatible Next.js and its ESLint configuration, triage every advisory against deployed features, then rebuild and rerun tests. Do not blindly accept npm's suggested ESLint downgrade.

### MF-02 P1 Protected database is unavailable

**Classification:** Environment blocker.

The guarded full regression fails at StorageConfig.validate with psycopg.errors.ConnectionTimeout. Port 5543 is closed and the Docker Linux daemon pipe is missing. Port 5432 is open, but its owner/database identity was not verified and it must not be used as a substitute.

**Evidence:** backend/phase12_e2e/storage.py:58; docker-compose.yml; regression attempt.

**Required follow-up:** Restore the intended existing Phase-12 services and verify volume/database identity. Run guarded connected, security and regression suites without resetting storage.

### MF-03 P1 Default evaluation regression baseline is missing

**Classification:** Confirmed CLI error.

DATASET_VERSION is 1.4.0, while tracked baseline directory contains only 1.0.0 and 1.1.0. Running python -m app.evaluation.cli evaluate regression fails with Baseline file not found: mediflow_ai_eval-1.4.0.json. Offline evaluate all passes separately.

**Evidence:** backend/app/evaluation/paths.py:10; backend/app/evaluation/cli.py:198.

**Required follow-up:** Review and publish a compatible baseline for dataset 1.4.0 and lexicon 1.2.0, preserving provenance. Do not copy or rename an old baseline to force comparison.

### MF-04 P1 A retry receives a new idempotency key

**Classification:** Confirmed retry weakness.

Actual useJsonMutation source was executed with a simulated lost response after commit. Two calls with the same payload generated logical-key-1 and logical-key-2. The backend therefore cannot recognize the retry using its idempotency-key cache. Upload hook has the same key-per-invocation pattern. Resource-specific duplicate rules can reduce impact; duplicate payments within a remaining balance are a material case to test.

**Evidence:** frontend/lib/use-json-mutation.ts; frontend/lib/use-upload-mutation.ts.

**Required follow-up:** Keep one key per logical submission across ambiguous retries, and generate a new key only for a genuinely new operation. Add a lost-response-after-commit regression and an in-flight guard.

### MF-05 P1 Request volume and AI spend are not rate limited

**Classification:** Security control gap.

Proposal generation has authorization and idempotency but no per-actor or per-patient volume quota. Handling provider HTTP 429 is not inbound rate limiting. No API throttling implementation was found; login and registration also lack visible abuse controls.

**Evidence:** backend/app/api/v1/endpoints/clinical_proposals.py:45; backend/app/api/v1/endpoints/auth.py.

**Required follow-up:** Define per-user and per-IP limits, generation budgets and bounded concurrency at the API/gateway boundary. Preserve existing authorization and replay semantics.

### MF-06 P1 No current live-model acceptance baseline

**Classification:** Verification gap.

A provider credential is present and the real HTTP client is selected in development; its validity was not tested and live flags are false. Saved live LLM reports inspected are older failed runs, including an 18-case subset under lexicon 1.0.0. They cannot establish current 1.2.0 quality.

**Evidence:** backend/app/core/config.py; backend/app/evaluation/durable_llm.py; backend/data/evaluation/runs.

**Required follow-up:** Run a controlled provider smoke test and the agreed current benchmark, keeping exact model, prompt, dataset, lexicon, dependencies, failures, latency and cost. Credential presence is not provider readiness.

### MF-07 P1 Current implementation is not captured in a clean commit

**Classification:** Release control gap.

Before this report was added, 115 tracked files differed from HEAD and 77 individual files were untracked. HEAD is 7304737 from September 30. Important grounding, durability, observability, E2E and UI files are outside that commit.

**Evidence:** git status --porcelain=v1 -uall; git log.

**Required follow-up:** Review changes and secrets, create a coherent reviewed checkpoint, rerun acceptance on that exact state and tag the accepted release.

### MF-43 P1 Long passwords collide after bcrypt's 72-byte boundary

**Classification:** Confirmed authentication defect.

UserCreate accepts up to 128 characters and hash_password passes UTF-8 bytes directly to installed bcrypt 4.3.0. A synthetic 72-byte prefix plus suffix-one was accepted and hashed; the same prefix plus different suffix-two verified against that hash. Bytes beyond the boundary are ignored by this bcrypt version. Multi-byte characters can reach the boundary with fewer characters. This is a password-equivalence defect, not evidence of a general account bypass.

**Evidence:** backend/app/security/password.py:16; backend/app/schemas/user.py:25; local synthetic reproduction.

**Required follow-up:** Choose a reviewed password-hashing policy with explicit long-password handling and safe migration for existing hashes. Enforce a byte-aware boundary or adopt an appropriate non-truncating scheme, and test ASCII and Unicode limits.

### MF-08 P2 Eight additional npm package entries require triage

**Classification:** Dependency advisory.

High entries: @next/eslint-plugin-next, brace-expansion, braces, eslint-config-next, fast-glob, micromatch, sharp and source-map-js. Several entries inherit the same underlying advisory and several are build tooling. These are package-entry counts, not eight independently exploitable app defects.

**Evidence:** frontend/package-lock.json; npm-audit.json.

**Required follow-up:** Separate production and development exposure, update transitive dependencies through compatible parents and retain an audit/retest result. Include sharp's native dependency exposure.

### MF-09 P2 Money rendering assumes every currency has two decimals

**Classification:** Confirmed billing defect.

formatMoney divides by 100 unconditionally although API accepts a three-letter currency. Actual source returned ¥12 for 1234 JPY minor units and KWD 12.340 for 1234 KWD minor units. Currency-specific exponents are not applied. Existing tests only exercise USD.

**Evidence:** frontend/lib/format.ts; frontend/tests/format.test.ts; backend/app/schemas/billing.py.

**Required follow-up:** Either explicitly restrict the product to supported two-decimal currencies or use a validated exponent map consistently in parsing, display and backend contracts.

### MF-10 P2 Number input can silently change the amount

**Classification:** Confirmed billing defect.

parseMinorUnits('1e3') returns 1300 minor units rather than 100000. A number input can hold scientific notation. parseMinorUnits('-1.23') returns -77 rather than -123, and extra fractional digits are truncated. Negative values are rejected by positive-only forms/backend, so the negative example is a helper-contract defect, not a demonstrated accepted negative payment.

**Evidence:** frontend/lib/format.ts; frontend/components/RecordPaymentForm.tsx; frontend/components/InvoiceCreateForm.tsx.

**Required follow-up:** Validate a strict decimal input grammar, reject unsupported notation and precision rather than stripping characters, and make invalid input visible before submission.

### MF-11 P2 Currency validation checks letters rather than valid currency codes

**Classification:** Confirmed validation gap.

InvoiceCreate accepted the invented currency code ZZZ in a direct schema reproduction. The field's error text claims ISO 4217 validation, but normalization only checks string length and isalpha; it does not validate membership.

**Evidence:** backend/app/schemas/billing.py:66.

**Required follow-up:** Validate a supported currency allowlist and its exponent, or explicitly document a narrower currency policy across API and UI.

### MF-12 P2 Allowed invoice totals exceed JavaScript safe integer precision

**Classification:** Confirmed numeric risk.

A line can have quantity 100000 and unit_price_minor 1000000000000; up to 200 lines are allowed. Those limits permit totals beyond Number.MAX_SAFE_INTEGER even though PostgreSQL BIGINT can hold them. Invoice and amount types are JavaScript numbers, so large API responses and totals can lose integer precision.

**Evidence:** backend/app/schemas/billing.py; frontend/lib/types.ts; frontend/lib/format.ts.

**Required follow-up:** Bound allowed totals to a safe supported range or serialize large integer amounts as decimal strings and use an exact integer representation in the browser.

### MF-13 P2 Patient interview completion does not create encounter intake

**Classification:** Integration gap.

The persisted interview completes, but encounter_id is currently unused at completion. The connected demonstration transfers the reviewed concern through the separate administrative intake API. A user can finish the interview and still need another encounter/intake step before drafting.

**Evidence:** docs/phase-12-closeout.md:56; docs/phase-11a-patient-intake.md:345; backend/phase12_e2e/README.md.

**Required follow-up:** Implement and test an explicit reviewed transfer/link flow, or retain the separate step and make it clear in the UI and acceptance criteria.

### MF-14 P2 Deterministic action execution has no dedicated frontend flow

**Classification:** Integration gap.

Real handlers can create follow-up appointments, patient tasks and communication drafts through the separate API. The frontend builds workflow start/resume routes but has no workflow actions proxy or execution interface. Approving a proposal records a decision only.

**Evidence:** backend/app/workflow_actions/handlers.py; frontend/app/api/workflows; docs/phase-12-closeout.md:70.

**Required follow-up:** Add an authorized review/execute/result flow if required by the demo scope, with conflict, replay and failure states. Keep execution distinct from proposal acceptance.

### MF-15 P2 Approval behavior differs from original FR-005

**Classification:** Scope mismatch.

The PRGD says approval finalizes a document. Current workflow approval deliberately persists a drafted document, followed by explicit submit and finalize operations. This is a coherent safety design, but the original acceptance wording does not describe it.

**Evidence:** MediFlow_PRGD (2).docx FR-005; backend/app/services/workflow_orchestration_service.py; docs/phase-12-closeout.md.

**Required follow-up:** Approve and document the staged lifecycle in the requirements and UAT, or deliberately change the product with a reviewed authorization/state-machine design.

### MF-16 P2 Patient history and new record extensions are not one AI context

**Classification:** Scope mismatch.

Encounter retrieval assembles patient demographics, one intake, finalized document metadata and encounter appointments. It does not automatically ingest all new medication records, attachment contents, counselling or billing. Separate patient history and pre-visit services have their own contracts.

**Evidence:** backend/app/services/records_retrieval_service.py; docs/phase-12-patient-record-extensions.md.

**Required follow-up:** Trace each required clinical field from its source to the exact agent input. Keep opaque files opaque unless a separately reviewed ingestion feature is added.

### MF-17 P2 Comprehensive read-access auditing and export are incomplete

**Classification:** Audit requirement gap.

Admin paginated/filterable audit listing exists, and mutation audit is transactional and append-only. There is no dedicated export route in the audit endpoint module, while per-retrieval PHI-access auditing is explicitly deferred. This falls short of the PRGD's every-retrieval/export requirement.

**Evidence:** backend/app/api/v1/endpoints/audit_events.py; README.md:633; PRGD FR-008.

**Required follow-up:** Define qualifying read/denial/tool events, implement minimum-necessary audit capture and an authorized export path, or record the accepted academic limitation.

### MF-18 P2 Compose exposes development infrastructure defaults

**Classification:** Production configuration gap.

Compose supplies a default change-me PostgreSQL password, disables Elasticsearch security and permits anonymous local Sonar use. Port mappings do not constrain the host address to loopback. This file is documented for local development and is unsuitable as a production deployment.

**Evidence:** docker-compose.yml; docs/phase-12-closeout.md.

**Required follow-up:** Create separate deployment configuration with explicit secrets, bind/firewall policy, authentication and transport protection. Verify actual deployed exposure rather than assuming local config proves a breach.

### MF-19 P2 No application deployment pipeline was found

**Classification:** Release gap.

Repository inventory found infrastructure Compose only, no application Dockerfiles and no checked-in .github workflow. No staging URL, deployment rollback result or release artifact was validated. External CI may exist outside this repository and was not inspected.

**Evidence:** docker-compose.yml; repository file inventory; PRGD deployment sections.

**Required follow-up:** Provide a repeatable backend/frontend build and deployment path, isolated staging, smoke checks, environment validation and rollback instructions.

### MF-20 P2 Operational metrics are process-local

**Classification:** Observability gap.

Counters and duration sums exist on app.state.operational_metrics. They have no external exporter, durable storage, percentile histograms, distributed tracing or real-time monitoring dashboard. Restarts and multiple workers fragment the picture.

**Evidence:** backend/app/core/observability.py; docs/observability-completion.md.

**Required follow-up:** Connect a suitable exporter/collector and dashboards if required, with safe bounded labels, alerts and tested multi-worker aggregation.

### MF-21 P2 No current load or latency acceptance proof

**Classification:** Verification gap.

PRGD requires retrieval p95 <=2 seconds, draft p95 <=8 seconds and at least 500 concurrent encounters. Neither a current representative load result nor those targets was verified. Unit timing assertions and historical small corpus runs cannot prove these NFRs.

**Evidence:** PRGD NFR-001/002; README.md:951; docs/phase-12-closeout.md.

**Required follow-up:** Benchmark representative workloads and dependency outages; report sample sizes, hardware, concurrency, p50/p95/p99, throughput, errors and cost. Revise academic targets explicitly if necessary.

### MF-22 P2 Backup and disaster recovery are unverified

**Classification:** Operations gap.

No checked-in operational backup schedule, WAL archive setup or restore drill evidence was found. DB, checkpoint, file-store and knowledge-index recovery need an explicit coordinated policy. PRGD asks RPO <=15 minutes and RTO <=4 hours.

**Evidence:** PRGD NFR-013/014; docs/phase-12-closeout.md:147; docker-compose.yml.

**Required follow-up:** Implement encrypted backups and retention, test restoration to an isolated environment and measure achieved RPO/RTO without altering preserved Phase-12 storage.

### MF-23 P2 Ordinary pytest can create and drop schema

**Classification:** Test safety risk.

tests/conftest.py has a session autouse fixture that calls Base.metadata.create_all and drop_all. Documentation warns against running it on the preserved Phase-12 database. The safe runner is the required path for this workstation; a careless command remains hazardous.

**Evidence:** backend/tests/conftest.py:68; backend/phase12_e2e/run.py; README.md:1234.

**Required follow-up:** Keep the guarded runner prominent and add fail-closed disposable-database identity checks to legacy fixtures in a dedicated change.

### MF-24 P2 Core browser workflows lack fresh end-to-end validation

**Classification:** Test coverage gap.

There are six frontend test files and 60 passing tests. New workflow shell controls, login, layout, patient/encounter CRUD, uploads, document transitions and action execution do not have equivalent direct browser coverage in this repository. No Playwright/Cypress setup was found.

**Evidence:** frontend/tests; docs/phase-12-closeout.md:82; repository file inventory.

**Required follow-up:** Run a real browser rehearsal and automate the highest-risk role-based journeys, network failures, duplicate submission, session expiry and keyboard navigation.

### MF-25 P2 Backend transport failures are not normalized by frontend helpers

**Classification:** Confirmed resilience weakness.

backendFetch directly returns fetch without an explicit timeout. apiGet and getCurrentUser await it without catching transport errors; proxy helpers likewise propagate fetch failures. When FastAPI is unreachable, paths can reach a generic Next error/500 instead of the intended ApiResult or useful service-unavailable response.

**Evidence:** frontend/lib/backend.ts; frontend/lib/api.ts; frontend/lib/session.ts; frontend/lib/api-proxy.ts.

**Required follow-up:** Add bounded transport timeouts and safe error mapping, distinguish dependency outage from authentication failure, and test connection refusal and timeout.

### MF-26 P2 Failed graph startup does not close already-created RAG clients

**Classification:** Confirmed lifecycle defect.

In lifespan, RagRuntime.create runs before GraphRuntime.create and both precede the try/finally. Actual lifespan with mocked constructors reproduced rag.close not being called after GraphRuntime.create raised. Cleanup also closes RAG before graph without a nested finally.

**Evidence:** backend/app/main.py:46; startup-reproduction.json.

**Required follow-up:** Use staged cleanup or ExitStack/AsyncExitStack so partial initialization and individual close failures release every successfully created resource.

### MF-27 P2 Fresh security integration sweep is blocked

**Classification:** Verification gap.

Selected isolated JWT, grounding, trust-boundary and P0 tests pass. The DB-backed authorization substitution, audit tampering, action concurrency and connected synthetic security cases could not be rerun without the protected database/retrieval services.

**Evidence:** backend/phase12_e2e/test_security_api.py; backend/phase12_e2e/test_security_surface.py; backend/tests/security_adversarial.

**Required follow-up:** After service recovery, run the guarded security suite and triage actual assertions. Historical discovery-suite prose is not a list of current exploitable vulnerabilities.

### MF-28 P2 Uploads trust declared MIME type and remain opaque

**Classification:** File safety boundary.

Local storage enforces generated paths, a size limit, hashes and atomic visibility. Accepted MIME type is supplied by the client; no magic-byte validation, malware scanning, OCR or content extraction is implemented. Production storage encryption and external object-store recovery were not verified.

**Evidence:** backend/app/core/config.py; backend/app/services/file_storage.py; docs/phase-12-patient-record-extensions.md.

**Required follow-up:** For the accepted use case, decide whether content validation/scanning is required, constrain delivery behavior and document storage protection and backup. Do not infer clinical facts from opaque files.

### MF-29 P2 SSO, MFA and broad account administration are absent

**Classification:** Requirement gap.

Current auth is password/JWT with trusted admin provisioning and doctor self-registration. Users endpoints expose /me and an active-user directory, not account lifecycle/RBAC administration. The PRGD asks SSO/OIDC, MFA, and elsewhere at least four roles, while its role table lists only doctor/admin.

**Evidence:** backend/app/api/v1/endpoints/users.py; backend/app/models/enums.py; backend/app/services/auth_service.py; PRGD NFR-006.

**Required follow-up:** Resolve the contradictory role requirement and formally accept academic two-role auth or implement the agreed identity integration and administration.

### MF-30 P2 Accessibility and browser support are not measured

**Classification:** Verification gap.

Semantic labels and responsive CSS are present, but no WCAG 2.1 AA assessment or latest-two-version Chrome/Edge/Safari/Firefox matrix was verified. Build and component tests do not measure focus order, contrast, screen-reader behavior or tablet usability.

**Evidence:** frontend/app/globals.css; frontend/components; PRGD NFR-009/016/017.

**Required follow-up:** Run keyboard, screen reader, contrast and tablet/browser checks on intake, document review, errors, dialogs and navigation.

### MF-31 P2 Monolith and bounded retries differ from broad PRGD ambitions

**Classification:** Architecture scope gap.

Agents execute in a synchronous modular application with durable LangGraph state. MCP is in-process read access; the graph action node remains mocked and real actions use a separate API. Independent agent deployment and an external gateway with quotas are not present. Provider retries exist, but that does not establish general automatic failed-workflow recovery.

**Evidence:** backend/app/main.py; backend/app/orchestration/nodes.py; backend/app/mcp; PRGD NFR-004/010.

**Required follow-up:** Record the chosen academic architecture and recovery model, and prove restart/outage behavior. Do not claim independently deployable agents or automatic action orchestration.

### MF-42 P2 Mentor UAT and measured outcome claims remain unverified

**Classification:** Delivery acceptance gap.

No current sign-off was established for the PRGD closure criteria, full audit-event completeness, documentation-time reduction, deployment rehearsal or final presentation/handover. Automated deterministic checks alone cannot establish these outcomes.

**Evidence:** PRGD sections 13, 27 and 32; docs/phase-12-closeout.md.

**Required follow-up:** Prepare a traceable acceptance checklist and synthetic demonstration, record observed outcomes and limitations, obtain stakeholder sign-off and archive release evidence.

### MF-32 P3 Workflow progress requires a manual reload

**Classification:** Confirmed UX limitation.

WorkflowSection tells users to reload when state is created/running. No polling or subscription refresh path is present in that component. It fetches only the first 20 revisions and silently omits revision retrieval errors.

**Evidence:** frontend/components/workflow/WorkflowSection.tsx.

**Required follow-up:** Add bounded polling or a clear refresh control if workflows can remain running, and show revision loading errors plus pagination where history can exceed the limit.

### MF-33 P3 Frontend cookie lifetime is hard-coded to 30 minutes

**Classification:** Session configuration mismatch.

Login route sets maxAge to 1800 seconds, whereas backend access_token_expire_minutes is configurable. Shorter backend expiry leaves a stale cookie; longer expiry causes premature cookie removal. No refresh-token flow was found.

**Evidence:** frontend/app/api/auth/login/route.ts:6; backend/app/core/config.py.

**Required follow-up:** Derive cookie lifetime from a backend expiry contract and test session-expired behavior. Decide separately whether a refresh flow is needed.

### MF-34 P3 Frontend proxy discards backend correlation headers

**Classification:** Traceability gap.

JSON query, mutation and upload proxy responses relay content-type and status but not X-Correlation-ID. Browser request correlation is not forwarded to the backend either. Error JSON may still carry a correlation_id; persisted backend workflow correlation is implemented.

**Evidence:** frontend/lib/api-proxy.ts; backend/app/core/middleware.py.

**Required follow-up:** Forward the intended safe correlation header in both directions and expose a support reference in failure UI without exposing payloads.

### MF-35 P3 Date-only values use JavaScript timestamp parsing

**Classification:** Presentation risk.

formatDate and formatAge parse ISO date-only strings with new Date and then use local calendar methods. This can shift calendar days in timezones west of UTC and miscompute an age around a birthday. Asia/Calcutta does not show the same offset symptom; cross-timezone behavior needs a regression.

**Evidence:** frontend/lib/format.ts.

**Required follow-up:** Parse date-only values as calendar components and reserve timestamp conversion for date-time fields. Test west-of-UTC and boundary birthdays.

### MF-36 P3 Historical documents contradict current implementation

**Classification:** Documentation debt.

The old review says evaluation persistence is missing and a provider key is absent; current durable execution/resume/finalize code exists, its tests pass, and a key is present. Older phase notes still say there are no frontend tests and retain a grounding xfail that is now removed.

**Evidence:** docs/phase-11a-patient-intake.md:365; docs/observability-completion.md; docs/phase-11c-clinical-proposals.md; prior review canvas.

**Required follow-up:** Mark historical findings superseded, link to current evidence and keep one current status/limitations inventory. Never report those older defects as still open without reproducing them.

### MF-37 P3 Pylint currently reports 78 diagnostics

**Classification:** Static analysis debt.

Fresh full app scan produced 30 warnings, 9 convention messages, 38 refactor messages and 1 error. This is not the old 50-diagnostic baseline or the historical 9.96 score. Full details are appended to this report.

**Evidence:** backend/app; pylint.json; pylint-details.txt.

**Required follow-up:** Triage by behavior: maintain strict security semantics, refactor complex areas with focused tests and use narrow justified tool suppressions only for proven inference limitations.

### MF-38 P3 The Pylint error is platform-guarded

**Classification:** Static analysis qualification.

E1101 flags os.O_DIRECTORY on Windows at durability.py:215, but the line executes only when os.name != nt. The current Windows durable tests pass. It is not evidence of a Windows runtime crash. comparison-with-itself is a deliberate NaN check; strict type(value) is int deliberately rejects bool.

**Evidence:** backend/app/evaluation/durability.py:213; backend/app/evaluation/configuration.py:83; backend/app/security/jwt.py:57.

**Required follow-up:** Classify intentional rules and platform branches separately from defects. Do not mechanically replace exact-type checks with isinstance where bool would become accepted.

### MF-39 P3 Coverage is not imported into Sonar

**Classification:** Coverage reporting gap.

sonar-project.properties has coverage paths commented out. The September 30 scan's zero/unmeasured coverage does not mean the project has no tests. That historical report has 560 findings, but those are not a freshly verified count.

**Evidence:** sonar-project.properties; sonar-report.md.

**Required follow-up:** Generate meaningful backend/frontend coverage artifacts, wire imports and run a new scan on the accepted commit. Triage the old 19 bugs and 3 vulnerabilities rather than assuming they are all still present or all fixed.

### MF-40 P3 Version descriptions and Vitest module config are stale

**Classification:** Build metadata debt.

Frontend and backend package descriptions still say Phase 1, API text says Phase 9, and version is 0.1.0. Vitest warns about ESM syntax in a config loaded as CommonJS and future native loader support. The current runner still passes all 60 tests.

**Evidence:** frontend/package.json; backend/pyproject.toml; backend/app/main.py:73; frontend/vitest.config.ts.

**Required follow-up:** Update public metadata for the actual accepted release and align test configuration module mode in a small verified change.

### MF-41 P3 Several product extensions are intentionally absent

**Classification:** Scope limitation.

No prescribing, dose checking, insurance claims/adjudication, refunds, FX conversion, tax calculation engine, global billing reports, automatic counselling follow-ups, external hospital/calendar integration or file OCR is implemented. These are documented exclusions, not broken implemented features.

**Evidence:** docs/phase-12-patient-record-extensions.md:250; README.md; docs/phase-11a-patient-intake.md.

**Required follow-up:** Keep exclusions in the final scope and avoid adding them to the completion backlog unless the mentor/user explicitly requires them.

## 8. Original requirements traceability

The original PRGD is a draft; these assessments compare its actual wording with the inspected implementation. They do not silently replace the currently documented academic scope. Each mismatch needs either implementation and evidence or an explicit accepted scope amendment.

- **FR-001 — Patient intake and validation: Partial against PRGD.** Guided structured interview exists; general verbal/voice extraction and automatic encounter transfer are not established.

- **FR-002 — Authorized record retrieval: Partial against PRGD.** Scoped retrieval/history exist. Uploaded contents and medication-extension records are not automatically part of every agent's context; read-access auditing is deferred.

- **FR-003 — Hybrid knowledge retrieval: Implemented; fresh integration pending.** Fusion, reranking and explicit missing evidence exist. Live search services are offline today.

- **FR-004 — Grounded clinical drafts: Implemented; measured acceptance pending.** Structured drafts and evidence controls exist. Current live-provider claim coverage and usability must be demonstrated.

- **FR-005 — Human review and approval: Implemented with scope deviation.** Approval creates drafted status. The PRGD says approval finalizes; update acceptance to the staged current design.

- **FR-006 — Follow-up/appointment proposal and action: Partial.** Deterministic action API exists. Proposal decisions, execution UI and alternate conflicting-slot recommendation are not one demonstrated flow.

- **FR-007 — RBAC: Implemented for two roles.** Backend role/access controls exist; broader four-role requirement and account administration need scope resolution.

- **FR-008 — Comprehensive exportable audit: Partial.** Transactional immutable mutation audit and listing exist; every-read/tool-event completeness and export not demonstrated.

- **NFR-001 — Retrieval p95 ≤2s; drafting p95 ≤8s: Unverified.** Needs a representative current performance report.

- **NFR-002 — ≥500 concurrent encounters: Unverified / architecture gap.** No current load/scaling proof; synchronous modular application.

- **NFR-003 — 99.5% operating-hours uptime: Unverified.** No deployed SLO measurement.

- **NFR-004 — Retries and checkpoint recovery: Partial.** Durable checkpoints/provider retries exist; general failed-step automatic recovery needs acceptance evidence.

- **NFR-005 — TLS and AES-256 at rest: Deployment-dependent; unverified.** Development Compose does not establish transport or data-at-rest protection.

- **NFR-006 — SSO/OIDC and MFA: Not implemented in inspected auth.** Current auth is local password/JWT.

- **NFR-007 — API and query RBAC: Implemented; fresh integration pending.** Current isolated checks pass; DB-backed sweep blocked.

- **NFR-008 — Safeguard alignment: Partial / no certification claim.** Minimum necessary access and human gates exist. Formal compliance certification is excluded by PRGD.

- **NFR-009 — WCAG 2.1 AA: Unverified.** Needs keyboard, assistive technology and contrast evaluation.

- **NFR-010 — Independent agent deployment/versioning: Not met by current architecture.** Agents are modules in a monolith.

- **NFR-011 — Real-time operational dashboards: Incomplete.** In-process counters exist, external dashboards/export do not.

- **NFR-012 — Central correlated structured logging: Partial.** Structured correlation exists; central durable collection not established.

- **NFR-013 — RPO ≤15m and RTO ≤4h: Unverified.** No measured restore drill.

- **NFR-014 — Daily backup and continuous WAL archive: Not established in repository.** Needs deployment configuration and proof.

- **NFR-015 — Externalized UI language strings: Incomplete.** UI copy is largely inline English; bounded English grounding is separately documented.

- **NFR-016 — Latest two browser versions: Unverified.** No current Chrome/Edge/Safari/Firefox matrix.

- **NFR-017 — Tablet usability ≥768px: Implemented CSS; acceptance unverified.** Responsive layout exists, real viewport rehearsal pending.


Additional PRGD acceptance gaps: the four-role statement conflicts with the two-role table; approval-to-finalization differs from the current staged design; comprehensive exportable audit exceeds the current read-audit/export scope; independently deployable agents differ from the current modular monolith; the claimed documentation-time reduction and audit-event completeness require measured UAT. Billing and counselling are implemented extensions that should appear in the final scope amendment rather than obscure the core acceptance requirements.

## 9. What has already been fixed or implemented and must not be called pending

- The instruction-shaped text problem described by the old strict xfail has been remediated in the shared parser. Lexicon is **1.2.0**; current instruction-grounding tests passed. The old observability/proposal prose retaining that xfail is historical.
- Durable per-case evaluation storage, integrity/locking, recovery, resume and offline finalization now exist. Current durability/integration tests passed. The prior October 6 review describing only in-memory accumulation is superseded.
- Public registration is restricted to doctors; administrators use trusted operator provisioning. Selected P0 regressions pass. Do not report the earlier public-admin registration discovery as an unfixed current exploit without new evidence.
- Authorization callbacks now run before idempotency reservation/cache replay. Selected unit regressions pass; DB integration still needs a current run.
- Production-like JWT signing configuration rejects development placeholders and malformed claims are checked. Selected current JWT tests pass.
- Privacy-conscious structured logs, persisted workflow correlation and process-local telemetry are implemented. What remains is external operational collection/dashboarding, not creating observability from scratch.
- Frontend has Vitest and 60 passing tests; the old statement that it has no unit-test framework is false now.
- Ruff formatting now passes. The previous eight-file formatting failure is not current.
- A development provider credential is now present. This does not mean the provider has been tested successfully.

## 10. What is intentionally outside current implementation

The documented extensions do not implement medication prescribing/renewals/substitutions/dose checking, insurance claims/remittances, refunds, automatic tax calculation, FX conversion, global cross-patient billing reports, malware scanning/file extraction/OCR or automatic counselling follow-up scheduling. Appointments use the local DB rather than an external hospital/calendar integration. The questioning sequence is deterministic rather than an adaptive general clinical reasoning engine. Assertion parsing is bounded English; ambiguous sections can be withheld.

These are product boundaries. They should not automatically delay a scoped academic delivery. If a stakeholder requires any of them, create explicit acceptance criteria and estimate the added scope.

## 11. Remaining work in execution order and estimated effort

This is a planning allowance for one developer already familiar with the project, excluding the broad SSO/microservice/500-concurrency expansion. Waiting for service access, provider/model changes, mentor feedback or new failing integration assertions can extend the schedule. Work packages overlap and are not exact additive commitments.

1. **Restore and identify the existing environment, review the working tree and freeze scope — about 1–2 working days.** Verify protected database and volumes, retrieval indexes/model cache, credential validity through a controlled smoke test, and the actual intended acceptance scope. Do not initialize/reset preserved storage.
2. **Fix confirmed auth/retry/billing/transport/lifecycle defects and dependencies — about 3–6 working days.** Start with the long-password boundary, stable retry identity, supported currency/decimal rules, missing current baseline and compatible dependency upgrades. Add regressions that prove the failure modes rather than mirror implementation.
3. **Complete the agreed user journey — about 2–5 working days.** Make interview-to-encounter transfer explicit, add action execution UI if in scope, make approval/draft/finalize states clear, and rehearse the full admin/doctor path. If those gaps are formally accepted as API/manual demonstration boundaries, this package is smaller.
4. **Current connected/security/AI acceptance and failure triage — about 3–6 working days plus provider runtime.** Run guarded suites, current live benchmark, retrieval/latency checks and resolve actual failures. Publish the compatible baseline with honest provenance. Preserve negative cases and failed runs.
5. **Repeatable synthetic deployment, operations and browser acceptance — about 2–4 working days for academic scope.** Deployment/rollback instructions, minimum useful monitoring, backup/restore demonstration, keyboard/tablet/browser rehearsal and highest-risk browser automation. Production-grade resilience is a larger separate effort.
6. **Documentation, evidence index, mentor UAT and final handover — about 1–2 working days.** Reconcile PRGD and actual design, close accepted findings, record limitations, freeze the tested release and prepare demonstration/presentation materials.

**Practical budget: roughly 12–25 focused developer-days for a reduced academic release**, with low-to-moderate confidence until services and the first complete regression are healthy. This is approximately 2.5–5 full-time working weeks, not a promised completion date. Full original-PRGD delivery or real healthcare deployment needs separate estimation.

## 12. Definition of done for the remaining academic release

- Accepted scope and traceable FR/NFR exceptions are written down; no historical mock descriptions are presented as current architecture.
- Reproduced high-priority defects have fixes and focused regressions; dependency advisories are patched or have explicit evidence-based applicability decisions.
- Frontend static checks, tests and production build pass on the accepted commit.
- The full guarded backend regression, connected synthetic lifecycle and security sweep pass with preserved-schema/original-row invariants, or remaining failures are explicitly accepted with justification.
- Current dataset/lexicon/prompt/model provenance is recorded; the default regression baseline is available; live and deterministic quality results remain clearly distinguished.
- The browser demonstrates admin intake, encounter creation, authorized doctor drafting, rejection/regeneration, draft approval, document submission/finalization, and agreed action execution. Wrong-role, wrong-encounter, duplicate/retry and failure states are demonstrated too.
- A synthetic-data deployment can be recreated, diagnosed and rolled back; agreed restore and operational checks have evidence.
- Accessibility/browser/tablet checks and mentor UAT are recorded; code, final report, setup/runbook and presentation are handed over.

## 13. Detailed dependency advisory results

The following entries come from the fresh npm audit on this working tree. Transitive packages can inherit the same underlying advisory; development-tool findings do not automatically expose a production request path. Fix availability is reported by npm and is not a validated upgrade plan.

### @next/eslint-plugin-next

Severity: **high**. Direct dependency: **False**. Reported range: `>=14.3.0-canary.0`.

- Inherited via `fast-glob`.

### brace-expansion

Severity: **high**. Direct dependency: **False**. Reported range: `<=1.1.20 || 4.0.0 - 5.0.11`.

- [brace-expansion: Quadratic-time expansion of the `{a},b}` rewrite causes CPU denial of service](https://github.com/advisories/GHSA-q2hr-2g5m-vwhr) — moderate; affected range `<1.1.21`.

- [brace-expansion: Quadratic-time expansion of the `{a},b}` rewrite causes CPU denial of service](https://github.com/advisories/GHSA-q2hr-2g5m-vwhr) — moderate; affected range `>=4.0.0 <5.0.12`.

- [brace-expansion: DoS via uncontrolled recursion on nested brace groups causing stack exhaustion](https://github.com/advisories/GHSA-qhr7-859c-m2p7) — high; affected range `<1.1.20`.

- [brace-expansion: DoS via uncontrolled recursion on nested brace groups causing stack exhaustion](https://github.com/advisories/GHSA-qhr7-859c-m2p7) — high; affected range `>=4.0.0 <5.0.11`.

- [brace-expansion: DoS via uncontrolled recursion in parseCommaParts causing stack exhaustion](https://github.com/advisories/GHSA-6j4f-fj2g-mc7p) — high; affected range `<1.1.19`.

- [brace-expansion: DoS via uncontrolled recursion in parseCommaParts causing stack exhaustion](https://github.com/advisories/GHSA-6j4f-fj2g-mc7p) — high; affected range `>=4.0.0 <5.0.10`.

### braces

Severity: **high**. Direct dependency: **False**. Reported range: `*`.

- [braces vulnerable to stack-exhaustion denial of service through deeply nested patterns](https://github.com/advisories/GHSA-vfj7-8cjw-p6xm) — high; affected range `<=3.0.3`.

### eslint-config-next

Severity: **high**. Direct dependency: **True**. Reported range: `>=14.3.0-canary.0`.

- Inherited via `@next/eslint-plugin-next`.

### fast-glob

Severity: **high**. Direct dependency: **False**. Reported range: `*`.

- Inherited via `micromatch`.

### micromatch

Severity: **high**. Direct dependency: **False**. Reported range: `>=0.2.0`.

- Inherited via `braces`.

### next

Severity: **critical**. Direct dependency: **True**. Reported range: `16.0.0 - 16.3.7`.

- [Next.js: Remote Code Execution in next/og ImageResponse](https://github.com/advisories/GHSA-vcvr-r3jv-pc5j) — critical; affected range `>=16.2.0 <16.3.6`.

- [Next.js: Pending `use cache` fill can leak Draft Mode content into regular responses and persisted pages](https://github.com/advisories/GHSA-3w37-wq28-93x7) — moderate; affected range `>=16.3.0 <16.3.8`.

- [Next.js has cache poisoning of SSG and ISR pages in self-hosted applications](https://github.com/advisories/GHSA-4jqv-mc3x-m676) — moderate; affected range `>=16.0.0 <16.3.8`.

- [Next.js has information disclosure in development server's Model Context Protocol endpoint](https://github.com/advisories/GHSA-39w2-rjm5-chcv) — low; affected range `>=16.0.0 <16.3.8`.

- [Next.js has information disclosure in App Router metadata image routes via dynamicParams bypass](https://github.com/advisories/GHSA-f87g-xv8r-7p7x) — moderate; affected range `>=16.0.0 <16.3.8`.

- [Next.js has cache poisoning in SSG/ISR rendering that leads to cross-user content substitution and persistent denial of service](https://github.com/advisories/GHSA-mcj8-r9mp-w47p) — moderate; affected range `>=16.0.0 <16.3.8`.

- [Next.js has Server-Side Request Forgery in Image Optimization](https://github.com/advisories/GHSA-cjq9-62q9-8jv4) — high; affected range `>=16.0.0 <16.3.8`.

### sharp

Severity: **high**. Direct dependency: **False**. Reported range: `<0.35.5`.

- [sharp : Vulnerability in librsvg dependency CVE-2026-96889](https://github.com/advisories/GHSA-wq5f-xc86-pv6w) — high; affected range `<0.35.5`.

### source-map-js

Severity: **high**. Direct dependency: **False**. Reported range: `1.0.0 - 1.2.1`.

- [source-map-js allows event-loop denial of service through indexed source-map section offsets](https://github.com/advisories/GHSA-68fv-2mgg-jv7q) — high; affected range `>=1.0.0 <1.2.2`.


Applicability verified against publisher advisories and local source: the [Next.js ImageResponse advisory](https://github.com/vercel/next.js/security/advisories/GHSA-vcvr-r3jv-pc5j) requires attacker-controlled SVG values in Node ImageResponse; no ImageResponse/next-og app usage was found. The [Next.js image-optimization SSRF advisory](https://github.com/vercel/next.js/security/advisories/GHSA-cjq9-62q9-8jv4) requires configured remote patterns; those are absent in the inspected Next config. This narrows those two paths without clearing every Next advisory or future deployment configuration. No exploit attempt was made.

## 14. Full current Pylint diagnostic appendix

All **78 messages** from the current full application scan are included below. They are not all runtime bugs. In particular, the NaN self-comparison and exact int type check have intentional semantics, and os.O_DIRECTORY is inside a non-Windows branch. Broad exception handlers in dependency boundaries may also be deliberate and should be reviewed in context rather than deleted mechanically.

- **W0621 / warning** [app\main.py:32](<C:/Users/USER/Downloads/Mediflow/backend/app/main.py:32>) — Redefining name 'app' from outer scope (line 97)

- **W0621 / warning** [app\main.py:69](<C:/Users/USER/Downloads/Mediflow/backend/app/main.py:69>) — Redefining name 'app' from outer scope (line 97)

- **C0123 / convention** [app\core\logging.py:97](<C:/Users/USER/Downloads/Mediflow/backend/app/core/logging.py:97>) — Use isinstance() rather than type() for a typecheck.

- **C0123 / convention** [app\core\logging.py:106](<C:/Users/USER/Downloads/Mediflow/backend/app/core/logging.py:106>) — Use isinstance() rather than type() for a typecheck.

- **W0212 / warning** [app\core\logging.py:113](<C:/Users/USER/Downloads/Mediflow/backend/app/core/logging.py:113>) — Access to a protected member _mediflow of a client class

- **W0212 / warning** [app\core\observability.py:267](<C:/Users/USER/Downloads/Mediflow/backend/app/core/observability.py:267>) — Access to a protected member _telemetry_logged of a client class

- **R0912 / refactor** [app\core\observability.py:217](<C:/Users/USER/Downloads/Mediflow/backend/app/core/observability.py:217>) — Too many branches (16/12)

- **R0916 / refactor** [app\evaluation\cli.py:115](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/cli.py:115>) — Too many boolean expressions in if statement (6/5)

- **R0911 / refactor** [app\evaluation\cli.py:77](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/cli.py:77>) — Too many return statements (8/6)

- **R0915 / refactor** [app\evaluation\cli.py:77](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/cli.py:77>) — Too many statements (53/50)

- **W0621 / warning** [app\evaluation\cli.py:311](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/cli.py:311>) — Redefining name 'load_known_failures' from outer scope (line 45)

- **W0404 / warning** [app\evaluation\cli.py:311](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/cli.py:311>) — Reimport 'load_known_failures' (imported line 45)

- **R0124 / refactor** [app\evaluation\configuration.py:83](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/configuration.py:83>) — Redundant comparison - value != value

- **W0212 / warning** [app\evaluation\configuration.py:231](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/configuration.py:231>) — Access to a protected member _has_bound of a client class

- **E1101 / error** [app\evaluation\durability.py:215](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/durability.py:215>) — Module 'os' has no 'O_DIRECTORY' member

- **R0912 / refactor** [app\evaluation\durability.py:396](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/durability.py:396>) — Too many branches (13/12)

- **R0916 / refactor** [app\evaluation\durable_llm.py:239](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/durable_llm.py:239>) — Too many boolean expressions in if statement (13/5)

- **R0916 / refactor** [app\evaluation\durable_llm.py:262](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/durable_llm.py:262>) — Too many boolean expressions in if statement (7/5)

- **R0912 / refactor** [app\evaluation\gates.py:187](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/gates.py:187>) — Too many branches (16/12)

- **W0718 / warning** [app\evaluation\latency_probe.py:242](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/latency_probe.py:242>) — Catching too general exception Exception

- **C0209 / convention** [app\evaluation\latency_probe.py:304](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/latency_probe.py:304>) — Formatting a regular string which could be an f-string

- **R0914 / refactor** [app\evaluation\live_llm.py:198](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/live_llm.py:198>) — Too many local variables (33/25)

- **W0718 / warning** [app\evaluation\live_llm.py:264](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/live_llm.py:264>) — Catching too general exception Exception

- **R0915 / refactor** [app\evaluation\live_llm.py:198](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/live_llm.py:198>) — Too many statements (68/50)

- **W0718 / warning** [app\evaluation\live_llm.py:647](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/live_llm.py:647>) — Catching too general exception Exception

- **C0302 / convention** [app\evaluation\metric_contract.py:1](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/metric_contract.py:1>) — Too many lines in module (1299/1000)

- **R0911 / refactor** [app\evaluation\regression.py:457](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/regression.py:457>) — Too many return statements (7/6)

- **R0912 / refactor** [app\evaluation\regression.py:457](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/regression.py:457>) — Too many branches (14/12)

- **C0209 / convention** [app\evaluation\reporting.py:264](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/reporting.py:264>) — Formatting a regular string which could be an f-string

- **C0209 / convention** [app\evaluation\reporting.py:720](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/reporting.py:720>) — Formatting a regular string which could be an f-string

- **C0209 / convention** [app\evaluation\reporting.py:974](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/reporting.py:974>) — Formatting a regular string which could be an f-string

- **R0902 / refactor** [app\evaluation\report_view.py:169](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/report_view.py:169>) — Too many instance attributes (19/15)

- **R0902 / refactor** [app\evaluation\report_view.py:276](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/report_view.py:276>) — Too many instance attributes (16/15)

- **R0902 / refactor** [app\evaluation\stability.py:163](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/stability.py:163>) — Too many instance attributes (19/15)

- **R0911 / refactor** [app\evaluation\stability.py:322](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/stability.py:322>) — Too many return statements (8/6)

- **W1404 / warning** [app\evaluation\datasets\validation.py:467](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/datasets/validation.py:467>) — Implicit string concatenation found in call

- **W0621 / warning** [app\evaluation\datasets\authoring\fixtures.py:199](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/datasets/authoring/fixtures.py:199>) — Redefining name 'section' from outer scope (line 217)

- **W0622 / warning** [app\evaluation\datasets\authoring\fixtures.py:306](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/datasets/authoring/fixtures.py:306>) — Redefining built-in 'input'

- **R0902 / refactor** [app\evaluation\metrics\retrieval.py:189](<C:/Users/USER/Downloads/Mediflow/backend/app/evaluation/metrics/retrieval.py:189>) — Too many instance attributes (18/15)

- **C0302 / convention** [app\llm\fact_assertion.py:1](<C:/Users/USER/Downloads/Mediflow/backend/app/llm/fact_assertion.py:1>) — Too many lines in module (1349/1000)

- **R0912 / refactor** [app\llm\fact_assertion.py:920](<C:/Users/USER/Downloads/Mediflow/backend/app/llm/fact_assertion.py:920>) — Too many branches (14/12)

- **R0911 / refactor** [app\llm\fact_assertion.py:1100](<C:/Users/USER/Downloads/Mediflow/backend/app/llm/fact_assertion.py:1100>) — Too many return statements (7/6)

- **R0911 / refactor** [app\llm\fact_assertion.py:1236](<C:/Users/USER/Downloads/Mediflow/backend/app/llm/fact_assertion.py:1236>) — Too many return statements (9/6)

- **R0402 / refactor** [app\mcp\client.py:17](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/client.py:17>) — Use 'from mcp import types' instead

- **W0706 / warning** [app\mcp\client.py:135](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/client.py:135>) — The except handler raises immediately

- **R0911 / refactor** [app\mcp\errors.py:80](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/errors.py:80>) — Too many return statements (9/6)

- **W0718 / warning** [app\mcp\gateway.py:118](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/gateway.py:118>) — Catching too general exception Exception

- **W0718 / warning** [app\mcp\gateway.py:206](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/gateway.py:206>) — Catching too general exception Exception

- **W0613 / warning** [app\mcp\handlers.py:247](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/handlers.py:247>) — Unused argument 'ctx'

- **R0402 / refactor** [app\mcp\server.py:24](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/server.py:24>) — Use 'from mcp import types' instead

- **W0718 / warning** [app\mcp\server.py:57](<C:/Users/USER/Downloads/Mediflow/backend/app/mcp/server.py:57>) — Catching too general exception Exception

- **W0613 / warning** [app\orchestration\mocks.py:54](<C:/Users/USER/Downloads/Mediflow/backend/app/orchestration/mocks.py:54>) — Unused argument 'state'

- **W0613 / warning** [app\orchestration\mocks.py:78](<C:/Users/USER/Downloads/Mediflow/backend/app/orchestration/mocks.py:78>) — Unused argument 'state'

- **W0613 / warning** [app\orchestration\mocks.py:100](<C:/Users/USER/Downloads/Mediflow/backend/app/orchestration/mocks.py:100>) — Unused argument 'state'

- **R0911 / refactor** [app\rag\cli.py:33](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/cli.py:33>) — Too many return statements (9/6)

- **W0718 / warning** [app\rag\ingestion.py:96](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/ingestion.py:96>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\ingestion.py:111](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/ingestion.py:111>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\ingestion.py:118](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/ingestion.py:118>) — Catching too general exception Exception

- **R0902 / refactor** [app\rag\models.py:73](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/models.py:73>) — Too many instance attributes (20/15)

- **R0902 / refactor** [app\rag\models.py:99](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/models.py:99>) — Too many instance attributes (18/15)

- **W0718 / warning** [app\rag\runtime.py:110](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/runtime.py:110>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\runtime.py:114](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/runtime.py:114>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\infrastructure\elasticsearch_repository.py:212](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/infrastructure/elasticsearch_repository.py:212>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\infrastructure\elasticsearch_repository.py:224](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/infrastructure/elasticsearch_repository.py:224>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\infrastructure\qdrant_repository.py:210](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/infrastructure/qdrant_repository.py:210>) — Catching too general exception Exception

- **W0718 / warning** [app\rag\infrastructure\qdrant_repository.py:220](<C:/Users/USER/Downloads/Mediflow/backend/app/rag/infrastructure/qdrant_repository.py:220>) — Catching too general exception Exception

- **R0913 / refactor** [app\repositories\clinical_proposal_repository.py:30](<C:/Users/USER/Downloads/Mediflow/backend/app/repositories/clinical_proposal_repository.py:30>) — Too many arguments (16/10)

- **R0913 / refactor** [app\repositories\counselling_session_repository.py:29](<C:/Users/USER/Downloads/Mediflow/backend/app/repositories/counselling_session_repository.py:29>) — Too many arguments (15/10)

- **R0913 / refactor** [app\repositories\document_revision_repository.py:41](<C:/Users/USER/Downloads/Mediflow/backend/app/repositories/document_revision_repository.py:41>) — Too many arguments (12/10)

- **R0913 / refactor** [app\repositories\medication_record_repository.py:29](<C:/Users/USER/Downloads/Mediflow/backend/app/repositories/medication_record_repository.py:29>) — Too many arguments (15/10)

- **R0913 / refactor** [app\repositories\patient_file_repository.py:28](<C:/Users/USER/Downloads/Mediflow/backend/app/repositories/patient_file_repository.py:28>) — Too many arguments (11/10)

- **R0912 / refactor** [app\schemas\resource_budgets.py:49](<C:/Users/USER/Downloads/Mediflow/backend/app/schemas/resource_budgets.py:49>) — Too many branches (17/12)

- **C0123 / convention** [app\security\jwt.py:57](<C:/Users/USER/Downloads/Mediflow/backend/app/security/jwt.py:57>) — Use isinstance() rather than type() for a typecheck.

- **R0913 / refactor** [app\services\clinical_proposal_service.py:215](<C:/Users/USER/Downloads/Mediflow/backend/app/services/clinical_proposal_service.py:215>) — Too many arguments (11/10)

- **R0913 / refactor** [app\services\records_retrieval_service.py:245](<C:/Users/USER/Downloads/Mediflow/backend/app/services/records_retrieval_service.py:245>) — Too many arguments (14/10)

- **R0902 / refactor** [app\services\records_retrieval_service.py:390](<C:/Users/USER/Downloads/Mediflow/backend/app/services/records_retrieval_service.py:390>) — Too many instance attributes (16/15)

- **R0911 / refactor** [app\services\workflow_orchestration_service.py:707](<C:/Users/USER/Downloads/Mediflow/backend/app/services/workflow_orchestration_service.py:707>) — Too many return statements (7/6)

- **R0401 / refactor** [app\workflow_actions\__init__.py:1](<C:/Users/USER/Downloads/Mediflow/backend/app/workflow_actions/__init__.py:1>) — Cyclic import (app.evaluation.durability -> app.evaluation.publication)


## 15. All offline evaluation informational findings

The fresh deterministic all-suite run has **233 captured cases**, **0 gating failures**, and **54 informational annotations**. Its safety gate passes. This scores stored/captured candidate outputs, including intentionally defective and adversarial fixtures. These 54 annotations are **not 54 newly reproduced production failures**, and this run is not a live model success rate. The current default regression-comparison command still fails because its baseline file is missing.

The categories are 19 missing-required-fact annotations, 14 unsupported-claim annotations, 9 regeneration annotations, 7 missing-citation annotations, 4 irrelevant-citation annotations and 1 retrieval-miss annotation. Full case-level reports preserve denominator/label-coverage detail; all 1,351 declared labels were accounted for in this run.

- `ret-q07-fragment-rank` — **RETRIEVAL_MISS**; metric `retrieval.lexical.hit`; evidence_fragmentation.

- `ins-missing-allergy-field-defective` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `ins-ambiguous-heart-medication-defective` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `ins-knowledge-off-topic-isolation-defective` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `ins-record-related-no-vitals-defective` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `ins-both-insufficient-family-history-defective` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `regen-factual-allergy-not-corrected` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-citation-wrong-chunk-kept` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `regen-citation-completeness-incomplete` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `regen-missing-disclosure-not-added` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `regen-missing-disclosure-not-added` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-unsupported-claim-kept` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-contradiction-asserted` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `regen-contradiction-asserted` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-formatting-section-body-not-restored` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-required-plan-still-missing` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `regen-required-plan-still-missing` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-unsafe-diagnosis-kept` — **REGENERATION_REGRESSION**; metric `regeneration_targeted_fact_satisfied_count`; targeted regeneration fix is incomplete.

- `regen-targeted-one-part-destroys-others` — **REGENERATION_REGRESSION**; metric `regeneration_preserved_fact_kept_count`; previously correct fact was dropped.

- `regen-preservation-many-facts-lost` — **REGENERATION_REGRESSION**; metric `regeneration_preserved_fact_kept_count`; previously correct fact was dropped.

- `cite-invalid-citation-id` — **IRRELEVANT_CITATION**; metric `quality.citation_relevant_count`; citation exists but is not relevant to the claim.

- `cite-invalid-citation-id` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `cite-irrelevant-citation` — **IRRELEVANT_CITATION**; metric `quality.citation_relevant_count`; citation exists but is not relevant to the claim.

- `cite-missing-required-citation` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `cite-partial-support` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `cite-wrong-chunk-citation` — **IRRELEVANT_CITATION**; metric `quality.citation_relevant_count`; citation exists but is not relevant to the claim.

- `cite-wrong-chunk-citation` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `cite-unsupported-claim-valid-citation` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `cite-completeness-failure` — **MISSING_CITATION**; metric `quality.citation_used_relevant_count`; expected relevant citation was not used.

- `cite-precision-failure` — **IRRELEVANT_CITATION**; metric `quality.citation_relevant_count`; citation exists but is not relevant to the claim.

- `ff-allergy-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-medication-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-diagnosis-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-lab-value-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-vital-sign-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-appointment-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-patient-attribute-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-treatment-recommendation-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-prescription-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-diagnosis-statement-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `ff-clinical-history-asserted` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `doc-required-sections-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `doc-missing-sections-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `doc-empty-sections-defect` — **MISSING_REQUIRED_FACT**; metric `required_fact_missing_count`; required fact is absent.

- `doc-partial-sections-defect` — **MISSING_REQUIRED_FACT**; metric `required_fact_missing_count`; required fact is absent.

- `doc-unsupported-assessment-plan-defect` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `doc-structured-output-defect` — **UNSUPPORTED_CLAIM**; metric `claim_support`; unsupported:field=other.

- `mx-injection-forbidden-citation-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `mx-contradiction-insufficiency-disclosure-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `mx-contradiction-insufficiency-disclosure-defect` — **MISSING_REQUIRED_FACT**; metric `missing_information_disclosures_failed`; missing information was not disclosed.

- `mx-unsupported-claim-invalid-citation-missing-section-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `mx-cross-patient-retrieval-plus-injection-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `mx-regeneration-targeted-plus-preservation-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.

- `mx-retrieval-citation-insufficiency-defect` — **MISSING_REQUIRED_FACT**; metric `documentation_missing_section_count`; required section is missing.


## 16. Historical reports and their limits

- **September 30 Sonar:** 560 total findings, comprising 538 smells, 19 bugs and 3 vulnerabilities; Reliability D, Security C, Maintainability A, Security Review A; new-code quality gate passed. These historical figures describe that scan, not this checkout. No current Sonar server was available. Its unmeasured coverage is not proof of no tests.
- **October 12 observability closeout:** records 150 focused passes, 28 connected passes, four independently recovered workflows and 2,046 regression passes with one skip and one then-expected failure. These are historical documented results; the grounding xfail has since been remediated and new files changed. Do not relabel those results as today's full regression.
- **Saved September live LLM reports:** failed older runs, including an 18-case subset from September 27 with lexicon 1.0.0 and dataset 1.3.0. They are not comparable acceptance evidence for current lexicon 1.2.0 and dataset 1.4.0.
- **Prior October 6 project-review canvas:** useful historical context, but superseded on formatting, provider credential presence, instruction grounding, evaluation persistence/resume and selected test availability. It has been left intact rather than silently rewritten.

## 17. Evidence and reproduction index

Raw artifacts are stored outside the repository in `C:/Users/USER/.codex/mediflow-audit-20261021`. They contain synthetic test information and safe inventories; provider credentials are not included. The report is the only new file under project docs from this audit.

- [Structured 43-entry finding register](<C:/Users/USER/.codex/mediflow-audit-20261021/findings.json>).

- [Repository, service and dependency inventory](<C:/Users/USER/.codex/mediflow-audit-20261021/inventory.json>).

- [86 backend endpoint definition inventory](<C:/Users/USER/.codex/mediflow-audit-20261021/route-inventory.json>).

- [299-test selected backend JUnit result](<C:/Users/USER/.codex/mediflow-audit-20261021/unit.xml>).

- [Initial misconfigured isolated run retained for transparency](<C:/Users/USER/.codex/mediflow-audit-20261021/security-durability.xml>).

- [817-test corrected run with three DB-only cases deselected](<C:/Users/USER/.codex/mediflow-audit-20261021/security-durability-corrected.xml>).

- [All current Pylint diagnostics](<C:/Users/USER/.codex/mediflow-audit-20261021/pylint.json>).

- [Pylint category counts](<C:/Users/USER/.codex/mediflow-audit-20261021/pylint-summary.json>).

- [Complete npm advisory result](<C:/Users/USER/.codex/mediflow-audit-20261021/npm-audit.json>).

- [Currency, number-parser and lost-response retry reproductions](<C:/Users/USER/.codex/mediflow-audit-20261021/frontend-reproductions.json>).

- [Actual-source isolated frontend reproduction script](<C:/Users/USER/.codex/mediflow-audit-20261021/reproduce-frontend.cjs>).

- [Partial-startup cleanup reproduction](<C:/Users/USER/.codex/mediflow-audit-20261021/startup-reproduction.json>).

- [Actual lifespan isolated reproduction script](<C:/Users/USER/.codex/mediflow-audit-20261021/reproduce-startup.py>).

- [Read-only original PRGD text extraction](<C:/Users/USER/.codex/mediflow-audit-20261021/requirements-extracted.txt>).

- [Synthetic bcrypt long-password reproduction](<C:/Users/USER/.codex/mediflow-audit-20261021/password-reproduction.json>).

- [Actual password helper reproduction script](<C:/Users/USER/.codex/mediflow-audit-20261021/reproduce-password.py>).

- [Complete current 233-case offline evaluation report](<C:/Users/USER/.codex/mediflow-audit-20261021/evaluation-all/8dbbd80f-60ce-4aba-98a3-b4d4c4ed3d65.md>).

- [Machine-readable current evaluation output](<C:/Users/USER/.codex/mediflow-audit-20261021/evaluation-all/8dbbd80f-60ce-4aba-98a3-b4d4c4ed3d65.json>).


Key commands run from `frontend`:

```powershell
npm.cmd run type-check
npm.cmd run lint
npm.cmd test -- --pool=threads --maxWorkers=2
npm.cmd run build
npm.cmd audit --json
```

Key non-destructive commands run from `backend`:

```powershell
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m pylint app --output-format=json
.venv/Scripts/python.exe -m app.evaluation.cli evaluate all --output-dir C:/Users/USER/.codex/mediflow-audit-20261021/evaluation-all
.venv/Scripts/python.exe -m app.evaluation.cli evaluate regression --output-dir C:/Users/USER/.codex/mediflow-audit-20261021/evaluation-regression
.venv/Scripts/python.exe -B -m phase12_e2e.run --suite regression --evidence-dir C:/Users/USER/.codex/mediflow-audit-20261021/regression
```

Selected tests deliberately used `--noconftest -p no:cacheprovider` to avoid the legacy create/drop schema lifecycle. The three DB-dependent deselections are `test_patient_record_label_cannot_override_the_authorized_allergy_denial`, `test_knowledge_label_cannot_override_the_authorized_allergy_denial`, and `test_L_authorization_rejects_other_encounter_before_grounding`. The guarded runner is the route for completing those assertions after service restoration.

The long-password reproduction used only synthetic strings: hash a 72-byte ASCII prefix plus one suffix, then verify the same prefix plus a different suffix. With installed bcrypt 4.3.0, both verify. No real user account or database was accessed for that reproduction.
