# 16 — Pending Work and Remediation Roadmap

Dependency-aware stages. Effort in person-days for one senior full-stack/ML engineer familiar with the codebase. Every task traces to issues in `15_COMPLETE_ISSUE_REGISTER.md`. Machine-readable: `machine-readable/remediation_roadmap.json`.

## Stage 0 — Baseline preservation  (4 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-00.1 | P1 | Freeze audit baseline and record scope decisions (billing, MCP, FR-005 finalize semantics, roles) | AUD-035, AUD-037 | - | 2 |
| T-00.2 | P1 | Bring all backend tests into CI (legacy-db suite) and fix the two orphaned/invalid tests | AUD-011 | - | 2 |

### T-00.1 — Freeze audit baseline and record scope decisions (billing, MCP, FR-005 finalize semantics, roles)

- **Priority:** P1 · **Related findings:** AUD-035, AUD-037
- **Affected files:** `RELEASE_SCOPE.md`; `ARCHITECTURE_DECISIONS.md`
- **Prerequisites:** -
- **Implementation approach:** Owner signs ADRs for open scope items; archive historical reports under docs/history.
- **Expected outcome:** Single authoritative scope
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** ADRs merged; README current
- **Required tests:** Docs link check

### T-00.2 — Bring all backend tests into CI (legacy-db suite) and fix the two orphaned/invalid tests

- **Priority:** P1 · **Related findings:** AUD-011
- **Affected files:** `backend/phase12_e2e/ephemeral_environment.py`; `.github/workflows/ci.yml`; `backend/tests/test_traffic_integration.py`
- **Prerequisites:** -
- **Implementation approach:** Add suite 'legacy' running tests/ with conftest under an owned receipt; engine-bound factory in race test; move instruction test to connected suite; meta-test for unselected files.
- **Expected outcome:** Every test runs in CI
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** CI executes ≈2,950 backend tests, 0 unselected
- **Required tests:** Meta-test

## Stage 1 — Critical blockers  (11.5 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-01.1 | P0 | Fix grounding claim segmentation and stop withholding record-supported statements | AUD-001 | T-00.2 | 5 |
| T-01.2 | P1 | Expire uncertain provider leases; readiness reports degraded AI capacity | AUD-004 | - | 2 |
| T-01.3 | P1 | Retry/backoff with Retry-After and consistent 503 mapping on start/resume | AUD-005 | T-01.2 | 2 |
| T-01.4 | P1 | Close public registration; admin invite flow; password policy | AUD-006 | - | 1.5 |
| T-01.5 | P1 | Forward client IP from BFF and configure trusted proxies; per-account lockout; fail-closed APP_ENV default | AUD-009, AUD-025 | - | 1 |

### T-01.1 — Fix grounding claim segmentation and stop withholding record-supported statements

- **Priority:** P0 · **Related findings:** AUD-001
- **Affected files:** `backend/app/llm/grounding.py`; `backend/app/llm/fact_assertion.py`
- **Prerequisites:** T-00.2
- **Implementation approach:** Abbreviation-aware segmentation or model-emitted claim spans; whole-sentence withholding; replay tests from captured raw outputs.
- **Expected outcome:** Drafts retain supported facts
- **Estimated effort:** 5 person-days
- **Acceptance criteria:** ≥95% supported-fact retention on 30-case set; 0 truncated tokens
- **Required tests:** Unit + replay + E2E

### T-01.2 — Expire uncertain provider leases; readiness reports degraded AI capacity

- **Priority:** P1 · **Related findings:** AUD-004
- **Affected files:** `backend/app/core/traffic.py`; `backend/app/llm/client.py`; `backend/app/api/v1/endpoints/health.py`
- **Prerequisites:** -
- **Implementation approach:** Lease TTL applies to uncertain leases; ConnectError terminal; /ready 200 with ai_capacity.
- **Expected outcome:** No permanent lockout
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** Forced timeout recovers ≤ lease_seconds
- **Required tests:** Fake-clock tests

### T-01.3 — Retry/backoff with Retry-After and consistent 503 mapping on start/resume

- **Priority:** P1 · **Related findings:** AUD-005
- **Affected files:** `backend/app/llm/structured.py`; `backend/app/services/workflow_orchestration_service.py`
- **Prerequisites:** T-01.2
- **Implementation approach:** Exponential backoff + jitter, honour Retry-After, circuit breaker, typed errors.
- **Expected outcome:** Resilient AI path
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** 429×2 then 200 succeeds
- **Required tests:** Mock-transport tests

### T-01.4 — Close public registration; admin invite flow; password policy

- **Priority:** P1 · **Related findings:** AUD-006
- **Affected files:** `backend/app/api/v1/endpoints/auth.py`; `backend/app/services/auth_service.py`
- **Prerequisites:** -
- **Implementation approach:** Admin-only user creation endpoint + UI; common-password check.
- **Expected outcome:** No anonymous accounts
- **Estimated effort:** 1.5 person-days
- **Acceptance criteria:** Unauthenticated register 401/404
- **Required tests:** API tests

### T-01.5 — Forward client IP from BFF and configure trusted proxies; per-account lockout; fail-closed APP_ENV default

- **Priority:** P1 · **Related findings:** AUD-009, AUD-025
- **Affected files:** `frontend/app/api/auth/login/route.ts`; `backend/app/core/traffic_middleware.py`
- **Prerequisites:** -
- **Implementation approach:** X-Forwarded-For from BFF; TRAFFIC_TRUSTED_PROXIES; lockout table.
- **Expected outcome:** Per-user throttling
- **Estimated effort:** 1 person-days
- **Acceptance criteria:** Client A cannot lock out B; unset APP_ENV refuses default secret
- **Required tests:** Integration + config tests

## Stage 2 — Core functional completion  (20.5 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-02.1 | P1 | Make retrieved protocols part of the draft with validated citations | AUD-002 | T-01.1, T-02.2 | 6 |
| T-02.2 | P1 | Calibrated relevance threshold and explicit 'no guideline found' path | AUD-003 | T-03.1 | 2.5 |
| T-02.3 | P1 | Complete the audit trail (denials, reads, downloads, AI executions, export, correct from-state) | AUD-007 | T-00.2 | 4 |
| T-02.4 | P1 | Ground pre-visit summary narrative strictly on verified claims | AUD-010 | T-01.1 | 2 |
| T-02.5 | P2 | FR-006 alternative slot proposal on conflict | AUD-029 | - | 1 |
| T-02.6 | P2 | Authorization & integrity fixes (clinical decisions role, encounter ownership, void lock, header validation, cross-patient pages) | AUD-012, AUD-013, AUD-014, AUD-015, AUD-016, AUD-024 | T-00.2 | 5 |

### T-02.1 — Make retrieved protocols part of the draft with validated citations

- **Priority:** P1 · **Related findings:** AUD-002
- **Affected files:** `backend/app/llm/prompts.py`; `backend/app/llm/schemas.py`; `backend/app/llm/citation_grounding.py`; `frontend/components/workflow/*`
- **Prerequisites:** T-01.1, T-02.2
- **Implementation approach:** Add non-diagnostic 'Protocol guidance' section requiring citation_ids from retrieved set; render citations.
- **Expected outcome:** FR-003/FR-004 acceptance
- **Estimated effort:** 6 person-days
- **Acceptance criteria:** ≥90% on-topic drafts cite ≥1 retrieved chunk
- **Required tests:** Citation tests + live eval

### T-02.2 — Calibrated relevance threshold and explicit 'no guideline found' path

- **Priority:** P1 · **Related findings:** AUD-003
- **Affected files:** `backend/app/rag/hybrid.py`
- **Prerequisites:** T-03.1
- **Implementation approach:** Threshold on rerank score; negative set calibration; UI message.
- **Expected outcome:** Negative queries handled
- **Estimated effort:** 2.5 person-days
- **Acceptance criteria:** ≥95% negatives evidence_found=false
- **Required tests:** Negative retrieval tests

### T-02.3 — Complete the audit trail (denials, reads, downloads, AI executions, export, correct from-state)

- **Priority:** P1 · **Related findings:** AUD-007
- **Affected files:** `backend/app/services/*`; `backend/app/api/v1/endpoints/audit_events.py`
- **Prerequisites:** T-00.2
- **Implementation approach:** Committed read audits; denial events; AI execution events; CSV/JSON export.
- **Expected outcome:** FR-008 met
- **Estimated effort:** 4 person-days
- **Acceptance criteria:** Every qualifying event audited once
- **Required tests:** Per-event integration tests

### T-02.4 — Ground pre-visit summary narrative strictly on verified claims

- **Priority:** P1 · **Related findings:** AUD-010
- **Affected files:** `backend/app/services/pre_visit_summary_service.py`; `frontend/components/pre-visit/SummaryNarrative.tsx`
- **Prerequisites:** T-01.1
- **Implementation approach:** Narrative built from verified claims; reconcile gaps; wording.
- **Expected outcome:** Consistent summaries
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** No displayed dropped claim
- **Required tests:** Service tests

### T-02.5 — FR-006 alternative slot proposal on conflict

- **Priority:** P2 · **Related findings:** AUD-029
- **Affected files:** `backend/app/services/workflow_action_service.py`
- **Prerequisites:** -
- **Implementation approach:** Next-free-slot search for doctor.
- **Expected outcome:** FR-006 met
- **Estimated effort:** 1 person-days
- **Acceptance criteria:** Alternatives returned
- **Required tests:** API tests

### T-02.6 — Authorization & integrity fixes (clinical decisions role, encounter ownership, void lock, header validation, cross-patient pages)

- **Priority:** P2 · **Related findings:** AUD-012, AUD-013, AUD-014, AUD-015, AUD-016, AUD-024
- **Affected files:** `backend/app/services/*`; `frontend/app/dashboard/patients/**`
- **Prerequisites:** T-00.2
- **Implementation approach:** Role+assignment checks; ownership validation; FOR UPDATE; header validation; notFound().
- **Expected outcome:** Integrity holds
- **Estimated effort:** 5 person-days
- **Acceptance criteria:** All listed repros fail safely
- **Required tests:** API/page tests

## Stage 3 — AI & RAG completion  (20 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-03.1 | P1 | Model-in-the-loop evaluation: replay corpus, negatives, injection set, version-bump lint | AUD-023, AUD-020 | T-01.1 | 8 |
| T-03.2 | P1 | PHI minimisation for provider prompts | AUD-008 | - | 3 |
| T-03.3 | P2 | Prompt delimiter hardening and intake extraction field guard | AUD-020, AUD-022 | T-03.1 | 2 |
| T-03.4 | P2 | Versioned atomic knowledge ingestion with reproducible citations | AUD-021 | - | 4 |
| T-03.5 | P2 | Proposal/summary safety & error mapping; provenance completeness | AUD-042, AUD-049, AUD-051 | T-01.3 | 3 |

### T-03.1 — Model-in-the-loop evaluation: replay corpus, negatives, injection set, version-bump lint

- **Priority:** P1 · **Related findings:** AUD-023, AUD-020
- **Affected files:** `backend/app/evaluation/**`; `backend/data/**`
- **Prerequisites:** T-01.1
- **Implementation approach:** Capture live outputs; replay in CI; add 30+ negatives and 20+ injections; prompt hash check.
- **Expected outcome:** Quality regressions caught
- **Estimated effort:** 8 person-days
- **Acceptance criteria:** Eval gate fails on AUD-001 regression
- **Required tests:** Replay eval

### T-03.2 — PHI minimisation for provider prompts

- **Priority:** P1 · **Related findings:** AUD-008
- **Affected files:** `backend/app/services/documentation_agent.py`; `backend/app/services/knowledge_retrieval_agent.py`
- **Prerequisites:** -
- **Implementation approach:** Field allow-list; remove direct identifiers; data manifest per call.
- **Expected outcome:** Minimised prompts
- **Estimated effort:** 3 person-days
- **Acceptance criteria:** Snapshots contain no identifiers
- **Required tests:** Prompt tests

### T-03.3 — Prompt delimiter hardening and intake extraction field guard

- **Priority:** P2 · **Related findings:** AUD-020, AUD-022
- **Affected files:** `backend/app/llm/prompts.py`; `backend/app/services/intake_questioning.py`
- **Prerequisites:** T-03.1
- **Implementation approach:** JSON-encoded data blocks; per-field updates.
- **Expected outcome:** Injection resistance
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** 0 delimiter leaks on adversarial set
- **Required tests:** Injection tests

### T-03.4 — Versioned atomic knowledge ingestion with reproducible citations

- **Priority:** P2 · **Related findings:** AUD-021
- **Affected files:** `backend/app/rag/ingestion.py`; `backend/app/rag/ids.py`
- **Prerequisites:** -
- **Implementation approach:** Alias swap; content hashes; snapshot cited text.
- **Expected outcome:** Consistent KB
- **Estimated effort:** 4 person-days
- **Acceptance criteria:** No stale versions retrievable
- **Required tests:** Ingestion tests

### T-03.5 — Proposal/summary safety & error mapping; provenance completeness

- **Priority:** P2 · **Related findings:** AUD-042, AUD-049, AUD-051
- **Affected files:** `backend/app/services/clinical_proposal_*`; `backend/app/services/pre_visit_summary_*`
- **Prerequisites:** T-01.3
- **Implementation approach:** Validate rationale; typed errors; record model ids; truncation markers.
- **Expected outcome:** Safer AI artefacts
- **Estimated effort:** 3 person-days
- **Acceptance criteria:** No 500s; provenance complete
- **Required tests:** Generator tests

## Stage 4 — Database & infrastructure  (11 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-04.1 | P2 | Database hardening: least-privilege roles, TRUNCATE guard, FK indexes, checkpoint migration job | AUD-039, AUD-047 | - | 3 |
| T-04.2 | P2 | Move LLM calls out of DB transactions; atomic checkpoint+domain persistence | AUD-026 | T-01.3 | 4 |
| T-04.3 | P3 | Idempotency scoping/TTL, optimistic concurrency, audit payload minimisation, lifecycle guards | AUD-040, AUD-045, AUD-050 | T-00.2 | 4 |

### T-04.1 — Database hardening: least-privilege roles, TRUNCATE guard, FK indexes, checkpoint migration job

- **Priority:** P2 · **Related findings:** AUD-039, AUD-047
- **Affected files:** `backend/alembic/versions/*`; `backend/app/db/*`
- **Prerequisites:** -
- **Implementation approach:** Migration role vs app role; REVOKE TRUNCATE; indexes; startup without DDL.
- **Expected outcome:** Hardened DB
- **Estimated effort:** 3 person-days
- **Acceptance criteria:** App role cannot TRUNCATE; FK index check passes
- **Required tests:** DB policy tests

### T-04.2 — Move LLM calls out of DB transactions; atomic checkpoint+domain persistence

- **Priority:** P2 · **Related findings:** AUD-026
- **Affected files:** `backend/app/services/workflow_orchestration_service.py`
- **Prerequisites:** T-01.3
- **Implementation approach:** Generate outside tx; persist via idempotent step/outbox.
- **Expected outcome:** No long transactions
- **Estimated effort:** 4 person-days
- **Acceptance criteria:** No tx spans provider call
- **Required tests:** Concurrency tests

### T-04.3 — Idempotency scoping/TTL, optimistic concurrency, audit payload minimisation, lifecycle guards

- **Priority:** P3 · **Related findings:** AUD-040, AUD-045, AUD-050
- **Affected files:** `backend/app/services/*`; `backend/app/models/*`
- **Prerequisites:** T-00.2
- **Implementation approach:** User-scoped keys + purge; version columns; references not free text.
- **Expected outcome:** Integrity/privacy
- **Estimated effort:** 4 person-days
- **Acceptance criteria:** Tests pass
- **Required tests:** Service tests

## Stage 5 — Engineering quality  (12 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-05.1 | P2 | Typing ratchet to whole backend; refactor god classes; split lexicon data | AUD-034, AUD-046 | T-00.2 | 10 |
| T-05.2 | P3 | Documentation consolidation | AUD-035 | T-00.1 | 2 |

### T-05.1 — Typing ratchet to whole backend; refactor god classes; split lexicon data

- **Priority:** P2 · **Related findings:** AUD-034, AUD-046
- **Affected files:** `backend/app/**`
- **Prerequisites:** T-00.2
- **Implementation approach:** Per-module strict mypy; extract use cases.
- **Expected outcome:** Maintainable codebase
- **Estimated effort:** 10 person-days
- **Acceptance criteria:** mypy app clean; no module >600 lines
- **Required tests:** mypy gate

### T-05.2 — Documentation consolidation

- **Priority:** P3 · **Related findings:** AUD-035
- **Affected files:** `README.md`; `docs/**`; `reports/**`
- **Prerequisites:** T-00.1
- **Implementation approach:** Current README/architecture/runbook; history archive.
- **Expected outcome:** Accurate docs
- **Estimated effort:** 2 person-days
- **Acceptance criteria:** Docs match runtime
- **Required tests:** Link check

## Stage 6 — Testing & security  (16 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-06.1 | P2 | Frontend security headers, CSRF/Origin checks, upload magic-byte validation, body limits | AUD-017, AUD-018, AUD-019 | - | 3 |
| T-06.2 | P2 | Contract-generated TS types + Playwright E2E for 10 core journeys + axe-core | AUD-031, AUD-043, AUD-030 | T-02.* | 6 |
| T-06.3 | P2 | Dependency/image remediation to zero HIGH for production profile | AUD-036 | - | 3 |
| T-06.4 | P3 | Frontend correctness fixes (timezone, pickers, confirmations, N+1) | AUD-032, AUD-033, AUD-044, AUD-048 | - | 4 |

### T-06.1 — Frontend security headers, CSRF/Origin checks, upload magic-byte validation, body limits

- **Priority:** P2 · **Related findings:** AUD-017, AUD-018, AUD-019
- **Affected files:** `frontend/next.config.mjs`; `frontend/lib/api-proxy.ts`; `backend/app/api/v1/endpoints/patient_files.py`
- **Prerequisites:** -
- **Implementation approach:** CSP/XFO/nosniff/HSTS; Origin middleware; sniffing; ASGI body limit.
- **Expected outcome:** Hardened surface
- **Estimated effort:** 3 person-days
- **Acceptance criteria:** Header scan + CSRF tests pass
- **Required tests:** Security tests

### T-06.2 — Contract-generated TS types + Playwright E2E for 10 core journeys + axe-core

- **Priority:** P2 · **Related findings:** AUD-031, AUD-043, AUD-030
- **Affected files:** `frontend/**`
- **Prerequisites:** T-02.*
- **Implementation approach:** openapi-typescript; Playwright; error states.
- **Expected outcome:** UI regressions caught
- **Estimated effort:** 6 person-days
- **Acceptance criteria:** E2E green in CI
- **Required tests:** E2E

### T-06.3 — Dependency/image remediation to zero HIGH for production profile

- **Priority:** P2 · **Related findings:** AUD-036
- **Affected files:** `backend/Dockerfile`; `frontend/Dockerfile`; `backend/constraints-*.txt`
- **Prerequisites:** -
- **Implementation approach:** Upgrade base images and ML stack; rescan.
- **Expected outcome:** Clean images
- **Estimated effort:** 3 person-days
- **Acceptance criteria:** 0 HIGH/CRITICAL
- **Required tests:** Trivy gate

### T-06.4 — Frontend correctness fixes (timezone, pickers, confirmations, N+1)

- **Priority:** P3 · **Related findings:** AUD-032, AUD-033, AUD-044, AUD-048
- **Affected files:** `frontend/components/**`
- **Prerequisites:** -
- **Implementation approach:** Local time, search pickers, confirm dialogs, batching.
- **Expected outcome:** Better UX
- **Estimated effort:** 4 person-days
- **Acceptance criteria:** Component tests pass
- **Required tests:** Component tests

## Stage 7 — Production hardening  (40 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-07.1 | P1 | Production platform: IaC, managed Postgres with PITR, managed search/vector, TLS, Cognito OIDC+MFA | AUD-038, AUD-041 | T-06.3 | 25 |
| T-07.2 | P1 | Observability: OTel traces/metrics, safe structured logs, dashboards, alerts | AUD-028 | T-07.1 | 5 |
| T-07.3 | P1 | Performance: model-serving worker, async I/O, caching, Redis/Postgres quota store; load tests | AUD-027 | T-04.2 | 10 |

### T-07.1 — Production platform: IaC, managed Postgres with PITR, managed search/vector, TLS, Cognito OIDC+MFA

- **Priority:** P1 · **Related findings:** AUD-038, AUD-041
- **Affected files:** `infra/ (new)`
- **Prerequisites:** T-06.3
- **Implementation approach:** Terraform/CDK on AWS ap-south-1 per reference architecture.
- **Expected outcome:** Deployable staging
- **Estimated effort:** 25 person-days
- **Acceptance criteria:** Staging passes NFR-003/005/006/013/014 checks + restore drill
- **Required tests:** Infra tests, DR drill

### T-07.2 — Observability: OTel traces/metrics, safe structured logs, dashboards, alerts

- **Priority:** P1 · **Related findings:** AUD-028
- **Affected files:** `backend/app/core/logging.py`; `backend/app/core/observability.py`
- **Prerequisites:** T-07.1
- **Implementation approach:** Allow-listed log fields; provider status; SLO alerts.
- **Expected outcome:** Diagnosable system
- **Estimated effort:** 5 person-days
- **Acceptance criteria:** Provider 429 visible on dashboard
- **Required tests:** Logging tests

### T-07.3 — Performance: model-serving worker, async I/O, caching, Redis/Postgres quota store; load tests

- **Priority:** P1 · **Related findings:** AUD-027
- **Affected files:** `backend/app/rag/*`; `backend/app/core/traffic.py`
- **Prerequisites:** T-04.2
- **Implementation approach:** Separate embedding/rerank service with batching; horizontal API workers.
- **Expected outcome:** NFR-001 under load
- **Estimated effort:** 10 person-days
- **Acceptance criteria:** p95 ≤2 s at 50 concurrent retrievals
- **Required tests:** k6/Locust in CI

## Stage 8 — Final release validation  (8 person-days)

| Task | Pri | Description | Issues | Prerequisites | Effort (d) |
|---|---|---|---|---|---|
| T-08.1 | P1 | Release validation: full E2E, recomputed scorecard, security review, clinical UAT | all | Stages 1-7 | 8 |

### T-08.1 — Release validation: full E2E, recomputed scorecard, security review, clinical UAT

- **Priority:** P1 · **Related findings:** all
- **Affected files:** `reports/`
- **Prerequisites:** Stages 1-7
- **Implementation approach:** Independent re-audit; qualified clinical reviewer sign-off.
- **Expected outcome:** Release decision
- **Estimated effort:** 8 person-days
- **Acceptance criteria:** All P0/P1 closed; conjunctive release criteria met
- **Required tests:** Full regression

## Totals and uncertainty

- **Pending tasks:** 31 (covering all 51 issues).
- **Estimated engineering effort:** **≈143 person-days** (≈7.2 person-months), range **114–200** days.
- Critical path: T-00.2 → T-01.1 → T-03.1 → T-02.1/T-02.2 → T-06.2 → T-07.* → T-08.1.
- Highest uncertainty: Stage 7 (cloud platform, SSO/MFA, compliance controls) and model-quality iteration in T-01.1/T-02.1/T-03.1 (depends on provider behaviour).
- Excluded: clinical validation/UAT by qualified reviewers, legal/privacy assessment (HIPAA/GDPR/DPDP), provider BAA/DPA procurement.
