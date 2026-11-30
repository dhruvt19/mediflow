# MediFlow — Complete Independent Project Audit Report

| | |
|---|---|
| Audit date | 2026-11-26 |
| Code audited | `616edc4` (`claude/presentation-walkthrough-fixes`; includes the formerly uncommitted Codex diff on top of `9579ca9`) |
| Auditor | Claude Code (Opus 5.5) with three read-only static sub-reviewers; all runtime work by the auditor |
| Evidence | `evidence/` (raw logs, JUnit, JSON probes), `working-notes/` (line-level reviews), `machine-readable/` |
| Scope limits | Clinical validity not assessed; no production environment exists; Docker images not rebuilt; 31 LLM calls (small n) |

---

## 1. Executive summary

MediFlow is a substantial, well-engineered academic system: a FastAPI modular monolith with LangGraph orchestration, hybrid RAG (Qdrant + Elasticsearch + cross-encoder), a real OpenAI-compatible LLM integration, a Next.js 16 BFF frontend, PostgreSQL with audited, idempotent mutations, and an exceptionally strict CI/evidence process. It installs and runs from a clean environment, and **3,257 of 3,265 test executions pass**. The manual clinical workflow works end to end in the browser.

The AI value proposition does not yet work. In live runs the documentation drafts **lost or corrupted the patient's clinical content** because of a grounding post-processing defect, **never cited the retrieved protocols**, and treated off-topic retrieval results as evidence. A single provider timeout can **lock a user out of all AI features indefinitely**. Security, audit and privacy gaps, plus the absence of any production platform, keep production readiness at roughly 38 %.

**Verdict: Functional Prototype** (MVP-grade engineering scaffolding). Details: [00](00_EXECUTIVE_SUMMARY.md), [17](17_FINAL_ENGINEERING_RECOMMENDATIONS.md).

## 2. Current project status

| Measure | Value |
|---|---|
| Implementation completion | ≈80 % (78–82) |
| Remaining implementation | ≈20 % |
| Verified functional completion | ≈64 % (60–67) |
| Core feature completion (I/E) | 81 % / 62 % |
| Production readiness | ≈38 % (34–42) |
| Confidence | Medium |

Computation and component scores: [14](14_PRODUCTION_READINESS_SCORECARD.md).

## 3. Actual system architecture and technology stack

Single FastAPI process (89 routes) hosting domain services, a LangGraph graph (intake → records → knowledge → documentation → human_review interrupt → mock workflow_action), an in-process RAG runtime, an LLM client with grounding validators, an unused MCP gateway and a SQLite quota store. Next.js 16 server components and 49 route handlers proxy to the API with httpOnly-cookie sessions. PostgreSQL 16 (27 tables incl. checkpoints), Elasticsearch 8.19.3, Qdrant 1.19.1, and a Groq-hosted `gpt-oss-120b`. Diagrams for system, FE↔BE, data, AI/RAG, auth and request lifecycle: [02](02_ARCHITECTURE_ANALYSIS.md). Stack table: [01 §4](01_REPOSITORY_INVENTORY.md).

## 4. Features

**Fully working:** patients CRUD/search; manual clinical documents and review state machine; authentication basics (JWT, throttled login); doctor isolation; LangGraph durable human-review interrupt; hybrid retrieval for on-topic queries; Qdrant/ES security; migrations.

**Working with limitations:**
* Intake, both manual and AI interview (AUD-022).
* Records retrieval (AUD-007, AUD-024).
* RAG (AUD-003).
* Review and approval (AUD-005).
* RBAC (AUD-006, AUD-015).
* Appointments (AUD-013).
* Billing (AUD-012).
* Files (AUD-018).
* Encounters (AUD-007).
* Proposals (AUD-015, AUD-051).

**Implemented but broken:**
* AI documentation drafts (AUD-001/002).
* Pre-visit summary grounding (AUD-010).
* Usage-control lease handling (AUD-004).
* Open self-registration (AUD-006).

**Partially implemented:** FR-006 actions (no alternative slot; mock graph node), FR-008 audit (missing reads/denials/AI events/export), MCP gateway (no runtime consumer), evaluation harness (not a model gate).

**Not implemented:**
* OCR/PDF/VLM document processing.
* SSO/MFA.
* TLS/at-rest encryption configuration.
* Monitoring dashboards and alerting.
* Automated backups and WAL archiving.
* Independent agent deployment.
* i18n.
* Horizontal scaling.

**Out of scope but shipped:** billing (PRGD §32.2).

Full matrix with requirement IDs, files, endpoints and I/E/P per row: [08](08_FEATURE_TRACEABILITY_MATRIX.md).

## 5. AI and RAG status

* LLM: **real** (31 live attempts; 25 OK, 6 provider rate-limited and mishandled).
* RAG: real and accurate on-topic (Recall@3 1.00, MRR@5 0.90), but there is no relevance threshold, so negatives are always "evidence found".
* Generation: raw model output was faithful, but the stored drafts were empty or corrupted after grounding, with 0 citations.
* Intake interview works end to end.
* Pre-visit summary narrative contradicts its own grounding.
* Prompt injection: not followed in 1 test, but delimiters leak.
* PHI is sent to the provider.

[06](06_AI_LLM_RAG_AUDIT.md).

## 6. Frontend status

Build, types, lint and 213 tests pass. Browser-verified login, dashboards, review/approve, XSS-safe rendering and tablet layout. Gaps:
* No security headers or CSRF/Origin checks.
* Cross-patient detail pages.
* Errors shown as empty states.
* Login throttle shared via the BFF.
* Hand-written types with no E2E tests.

[04](04_FRONTEND_AUDIT.md).

## 7. Backend status

Clean layering, strong validation, uniform error envelopes, idempotent audited mutations, overlap constraints. Defects:
* Lease lockout.
* Retry/backoff.
* Wrong status codes (500s).
* Header validation.
* Void/payment race.
* Cross-patient references.
* Admin clinical decisions.
* LLM calls inside transactions.
* 316 mypy errors outside the 4-file gate.

[05](05_BACKEND_AUDIT.md).

## 8. Database status

Migrations are reversible with no drift. Persistence across restarts is verified, and the append-only trigger blocks UPDATE/DELETE. Gaps:
* TRUNCATE is allowed.
* The app runs as schema owner.
* 27 unindexed foreign keys.
* No automated backups or retention jobs.
* Knowledge ingestion is not atomic across stores.

[07](07_DATABASE_AND_INFRASTRUCTURE_AUDIT.md).

## 9. Testing results

| Suite | Result |
|---|---|
| Backend offline | 1,442 pass |
| Guards | 14 pass |
| DB-backed legacy (not in CI) | 1,295 pass / 2 fail / 6 skip |
| Acceptance | connected 28, plumbing 5, lifecycle 23, security 199, transport 1 |
| Orphan | 1 pass |
| Scripts | 36 pass |
| Frontend | 213 pass |
| Coverage (offline selection) | 68 % |

Both failures are test-infrastructure problems, not product bugs. The product's concurrent idempotency was verified live. [11](11_TESTING_AND_COVERAGE_REPORT.md), live scenarios [09](09_END_TO_END_TEST_REPORT.md) (54 scenarios: 33 pass, 3 partial, 18 fail).

## 10. Security findings

**P1:**
* Open doctor registration and weak passwords.
* Audit gaps (denials, reads, downloads, AI events).
* PHI sent to the external LLM.
* Shared login throttle.
* Lease-lockout denial of service.

**P2:**
* No security headers or CSRF/Origin checks.
* Upload MIME trust.
* Body parsing before auth (suspected).
* Header 500s.
* Prompt delimiters.
* Fail-open config.
* TRUNCATE bypass.
* 108 HIGH image advisories accepted.

**Verified strong:** SQLi and XSS resistance, JWT pinning, non-disclosing scoping, supply-chain pinning, CORS.

[10](10_SECURITY_AND_PRIVACY_AUDIT.md).

## 11. Technical debt

Grounding complexity (`fact_assertion.py` is 1,349 lines and causes the P0), two god services, a 17.7k-line evaluation package, partial typing, duplicated authorization rules, documentation sprawl (≈108k lines of reports and evidence) and scope creep. Incremental remediation is recommended, not a rewrite. [13](13_CODE_QUALITY_AND_TECHNICAL_DEBT.md).

## 12. Performance and reliability

* Health: 242 req/s with traffic controls on, 488 req/s with them off.
* CRUD lists: ~58 req/s at concurrency 10.
* RAG: 0.7–0.9 req/s; p95 1.8 s for one user, 12.6 s at 10 concurrent.
* Warm draft: 6–7 s; cold: 38 s.
* Durable restart: verified.
* NFR-002 (500 concurrent encounters) is not achievable as built.

[12](12_PERFORMANCE_AND_RELIABILITY_REPORT.md).

## 13. Production readiness assessment

| Area | Readiness |
|---|---|
| Core functionality | 39.5 |
| AI/RAG | 20 |
| Backend/data | 55 |
| Frontend | 50 |
| Testing | 45 |
| Security | 30 |
| DevOps | 25 |
| Code/docs | 50 |
| **Weighted** | **38.4 %** |

The main blockers are AUD-001…005, the platform gap (AUD-038), image advisories (AUD-036), observability (AUD-028) and the absence of clinical/privacy approval. [14](14_PRODUCTION_READINESS_SCORECARD.md).

## 14. Prioritised issue inventory (P0/P1)

| ID | Sev | Title |
|---|---|---|
| AUD-001 | P0 | Grounding discards record-supported statements and corrupts clinical text |
| AUD-002 | P1 | Retrieved protocols never reach the document (0 citations) |
| AUD-003 | P1 | No retrieval relevance threshold; off-topic → evidence_found=true |
| AUD-004 | P1 | Provider lease leak → permanent AI lockout, `/ready` 503 |
| AUD-005 | P1 | No backoff / Retry-After; inconsistent 500 vs 503 |
| AUD-006 | P1 | Unauthenticated doctor self-registration; weak passwords |
| AUD-007 | P1 | Audit gaps: denials, reads, downloads, AI calls; no export |
| AUD-008 | P1 | Identifiable PHI sent to external LLM |
| AUD-009 | P1 | All logins share one throttle bucket via BFF |
| AUD-010 | P1 | Pre-visit summary shows unverifiable claims as grounded |
| AUD-011 | P1 | 1,303 DB-backed tests not in CI; orphan/invalid tests |
| AUD-038 | P1 | Production platform prerequisites absent |

All 51 issues (P0 1, P1 11, P2 27, P3 12) with root cause, reproduction, fix, effort and acceptance criteria: [15](15_COMPLETE_ISSUE_REGISTER.md) · `machine-readable/issue_register.{json,csv}`.

## 15. Implementation roadmap

| Stage | Focus | Person-days |
|---|---|---|
| 0 | Baseline & CI coverage | 4 |
| 1 | Critical blockers (grounding, leases, backoff, registration, throttle) | 11.5 |
| 2 | Core completion (citations, relevance, audit, summaries, FR-006, integrity) | 20.5 |
| 3 | AI & RAG (evaluation, PHI, delimiters, ingestion, provenance) | 20 |
| 4 | Database & infrastructure | 11 |
| 5 | Engineering quality | 12 |
| 6 | Testing & security | 16 |
| 7 | Production hardening | 40 |
| 8 | Release validation | 8 |

Total ≈143 person-days (range 115–200), excluding clinical validation and legal/privacy review. [16](16_PENDING_WORK_AND_REMEDIATION_ROADMAP.md).

## 16. Final engineering verdict

**Functional Prototype.** The engineering foundation is beyond prototype quality. The product's defining capability, grounded and cited AI documentation, does not yet produce usable output, and production prerequisites are absent. The fastest path to MVP is ≈25–30 person-days of focused work on AUD-001…005 with a replay-based evaluation gate.
