# 15 — Complete Issue Register

Generated from the single structured source (`machine-readable/issue_register.json` / `.csv`). Duplicate symptoms are merged under one root cause; original reviewer IDs (BE-xx, AI-xx, FE-xx in `working-notes/`) are listed in *Source refs*.

**Totals:** 51 issues — P0 1, P1 11, P2 27, P3 12.  
**Confidence:** runtime-confirmed 23, confirmed by code reading 27, suspected 1.  
**Type:** BUG 29, DESIGN-GAP 6, ENHANCEMENT 7, MISSING 5, TEST-GAP 4.

Severity: P0 critical blocker · P1 high · P2 medium · P3 low. *Effort* is engineering hours for the fix including tests, excluding review/clinical sign-off.

## Summary table

| ID | Sev | Conf | Type | Title | Component | Effort (h) |
|---|---|---|---|---|---|---|
| [AUD-001](#aud-001) | P0 | RC | BUG | Grounding post-processor discards record-supported statements and corrupts clinical text in AI drafts | AI documentation (FR-004) | 32 |
| [AUD-002](#aud-002) | P1 | RC | DESIGN-GAP | Retrieved hospital protocols never reach the generated document (no citations in any live draft) | AI documentation / RAG (FR-003, FR-004) | 40 |
| [AUD-003](#aud-003) | P1 | RC | BUG | No retrieval relevance threshold: off-topic queries always return evidence_found=true | RAG retrieval (FR-003) | 16 |
| [AUD-004](#aud-004) | P1 | RC | BUG | Provider lease leak: one LLM timeout permanently locks the user out of all AI features and fails /ready | LLM usage controls | 12 |
| [AUD-005](#aud-005) | P1 | RC | BUG | Provider rate limits/transient errors: immediate retries, Retry-After ignored, inconsistent 500 vs 503 | LLM client / workflow API | 12 |
| [AUD-006](#aud-006) | P1 | RC | BUG | Unauthenticated self-registration creates active doctor accounts; weak passwords accepted | Authentication | 8 |
| [AUD-007](#aud-007) | P1 | RC | BUG | Audit trail gaps: access denials, reads, downloads and AI/retrieval calls are not recorded; no export | Audit (FR-002, FR-008) | 24 |
| [AUD-008](#aud-008) | P1 | CC | DESIGN-GAP | Identifiable patient data (full name, DOB, all intake fields) is sent to an external LLM provider | Privacy / AI | 16 |
| [AUD-009](#aud-009) | P1 | CC | BUG | All browser logins share one rate-limit bucket (the Next.js server IP) | Frontend BFF / auth | 6 |
| [AUD-010](#aud-010) | P1 | RC | BUG | Pre-visit summary displays claims its own grounding marked unverifiable; UI calls it 'grounded' | AI pre-visit summary | 16 |
| [AUD-011](#aud-011) | P1 | RC | TEST-GAP | 1,303 DB-backed backend tests are never executed in CI; orphaned security test; one invalid concurrency test | Testing / CI | 12 |
| [AUD-038](#aud-038) | P1 | CC | MISSING | Production platform prerequisites absent (deployment target, TLS, SSO/MFA, monitoring, automated backups, DR) | DevOps / NFR-003,005,006,010-014 | 240 |
| [AUD-012](#aud-012) | P2 | RC | BUG | Payment can be recorded on a voided invoice (void/payment race) | Billing | 4 |
| [AUD-013](#aud-013) | P2 | RC | BUG | Cross-patient encounter references accepted; nonexistent encounter → 500 | Appointments / proposals / summaries | 6 |
| [AUD-014](#aud-014) | P2 | RC | BUG | Detail pages render another patient's record under the wrong patient context | Frontend | 3 |
| [AUD-015](#aud-015) | P2 | RC | BUG | Administrators (non-clinicians) can decide clinical proposals and reject workflows | Authorization (FR-007) | 4 |
| [AUD-016](#aud-016) | P2 | RC | BUG | Unvalidated Idempotency-Key / X-Correlation-ID headers: 500s and forgeable audit correlation | API / audit | 4 |
| [AUD-017](#aud-017) | P2 | RC | MISSING | No browser security headers, no CSRF/Origin checks on BFF mutations | Frontend security | 8 |
| [AUD-018](#aud-018) | P2 | RC | BUG | File uploads trust the client content-type; blob writes not atomic with the DB | Patient files | 8 |
| [AUD-019](#aud-019) | P2 | S | BUG | No global request-body limit; bodies parsed before authentication | API hardening | 4 |
| [AUD-020](#aud-020) | P2 | RC | BUG | Prompt data delimiters are not escaped; injected delimiters leak into stored drafts | AI safety | 6 |
| [AUD-021](#aud-021) | P2 | CC | DESIGN-GAP | Knowledge ingestion has no cross-store consistency or version retirement; citations not reproducible | RAG ingestion | 24 |
| [AUD-022](#aud-022) | P2 | CC | BUG | Intake LLM extraction can fill/overwrite other required fields; verbatim fallback unlabeled | AI intake (FR-001) | 8 |
| [AUD-023](#aud-023) | P2 | CC | TEST-GAP | AI evaluation mostly scores hand-written fixtures; no negative retrieval set; prompts changed without version bump | AI evaluation | 40 |
| [AUD-024](#aud-024) | P2 | CC | BUG | Divergent patient-authorization rules; patient history exposes other doctors' finalized notes | Authorization | 10 |
| [AUD-025](#aud-025) | P2 | CC | BUG | Configuration fails open when APP_ENV is unset | Configuration | 3 |
| [AUD-026](#aud-026) | P2 | CC | DESIGN-GAP | LLM calls run inside open DB transactions holding advisory locks; checkpoint/domain writes not atomic | Orchestration reliability | 24 |
| [AUD-027](#aud-027) | P2 | RC | DESIGN-GAP | RAG retrieval is CPU-bound in-process: ~0.8 req/s, p95 12.6 s at 10 concurrent | Performance (NFR-001/002) | 60 |
| [AUD-028](#aud-028) | P2 | RC | MISSING | Observability: logs drop message text and stack traces; provider failures lack status; metrics per-process and public | Observability (NFR-011/012) | 24 |
| [AUD-029](#aud-029) | P2 | RC | MISSING | Conflicting follow-up slot is rejected but no alternative slot is proposed | Workflow actions (FR-006) | 8 |
| [AUD-030](#aud-030) | P2 | CC | BUG | Frontend shows backend failures as empty states and loses error details | Frontend UX | 10 |
| [AUD-031](#aud-031) | P2 | CC | TEST-GAP | Frontend types hand-written; tests mock fetch; no contract or browser E2E tests | Frontend testing | 32 |
| [AUD-032](#aud-032) | P2 | CC | BUG | Time-zone handling: counselling default time in UTC in a local input; server-rendered times unlabelled | Frontend | 3 |
| [AUD-033](#aud-033) | P2 | CC | BUG | Patient/doctor pickers silently capped at 100 with no search | Frontend | 6 |
| [AUD-034](#aud-034) | P2 | RC | TEST-GAP | Type checking covers 4 files; whole backend has 316 mypy errors in 85 files | Code quality | 40 |
| [AUD-036](#aud-036) | P2 | CC | MISSING | Container images carry 108 HIGH advisories under a time-boxed engineering risk acceptance | Dependency security | 24 |
| [AUD-039](#aud-039) | P2 | RC | BUG | Database hardening gaps: TRUNCATE bypasses append-only audit; app connects as owner; 27 unindexed FKs | Database | 10 |
| [AUD-042](#aud-042) | P2 | CC | BUG | Proposal rationale not safety-checked; safety/unknown-kind failures surface as HTTP 500; silent evidence truncation | AI proposals / summaries | 10 |
| [AUD-049](#aud-049) | P2 | CC | BUG | Proposal-generation contract not implemented (encounter_limit ignored, encounter_id not scoping evidence) | AI proposals | 4 |
| [AUD-035](#aud-035) | P3 | RC | ENHANCEMENT | Documentation sprawl and drift (≈108k lines of reports/docs vs ≈63k lines of application code) | Documentation | 16 |
| [AUD-037](#aud-037) | P3 | CC | DESIGN-GAP | Scope drift and dead paths: billing shipped though out of scope; MCP gateway unused; graph workflow_action node still a mock | Architecture | 8 |
| [AUD-040](#aud-040) | P3 | CC | BUG | Idempotency keys not scoped to caller and retained forever with PHI responses; GET endpoints write | API | 6 |
| [AUD-041](#aud-041) | P3 | CC | ENHANCEMENT | Auth hardening: no aud/iss, no server-side revocation/logout, no per-account lockout | Authentication | 12 |
| [AUD-043](#aud-043) | P3 | CC | ENHANCEMENT | UX/accessibility gaps: no confirmations on irreversible actions, focus bugs, no loading UI | Frontend (NFR-009) | 12 |
| [AUD-044](#aud-044) | P3 | CC | ENHANCEMENT | N+1 and duplicate reads (patient names per row, /users/me twice per navigation, history queries) | Performance | 8 |
| [AUD-045](#aud-045) | P3 | CC | BUG | Record lifecycle inconsistencies: documents editable after encounter closure; PATCH patient full-replace; edit ownership inconsistent | Domain rules | 12 |
| [AUD-046](#aud-046) | P3 | CC | ENHANCEMENT | Maintainability hot spots: god classes (886/734 lines), 1,349-line assertion lexicon, 17.7k-line evaluation package | Code quality | 40 |
| [AUD-047](#aud-047) | P3 | CC | BUG | Production startup coupled to test-safety logic (hard-coded protected test port 5543) and needs DDL privileges | Backend startup | 8 |
| [AUD-048](#aud-048) | P3 | CC | BUG | Intake flow inconsistencies (duplicate data entry; doctor-facing intake routes unreachable) | Intake | 12 |
| [AUD-050](#aud-050) | P3 | CC | ENHANCEMENT | Optimistic concurrency missing on several mutable aggregates; free-text PHI in append-only audit metadata | Data integrity / privacy | 12 |
| [AUD-051](#aud-051) | P3 | CC | ENHANCEMENT | AI provenance incomplete and misc AI design issues (proposals lack model id; model chooses document_type; read path may create indexes) | AI governance | 10 |

Total estimated remediation effort for listed issues: **977 h** (≈122 person-days), of which the platform item AUD-038 is 240 h.

## AUD-001

### Grounding post-processor discards record-supported statements and corrupts clinical text in AI drafts

- **Severity:** P0 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** AI documentation (FR-004)
- **Affected files:** `backend/app/llm/grounding.py:99-125 (split_claims)`; `backend/app/llm/fact_assertion.py:423-460`; `backend/app/services/documentation_agent.py:72-90`
- **Current behaviour:** Raw model output for a C. difficile encounter correctly listed setting, penicillin allergy, clindamycin and the chief complaint with valid claimed_facts; the stored draft became 'Hospital inpatient, shared room. difficile infection.'. In 2 of 2 normal workflow runs the Subjective section was replaced by 'Insufficient evidence…' although the intake record contained the complaint. 4/4 live drafts were flagged document_insufficient.
- **Expected behaviour:** Record-supported statements survive grounding verbatim; unsupported claims are withheld without altering the meaning of neighbouring text.
- **Root cause:** split_claims ends a claim at every '.', '!' or '?' except digit.digit, so abbreviations (C. difficile, Dr., e.g., q.d.) split claims mid-phrase; each fragment is validated independently, so supported fragments fail and meaningless fragments pass.
- **Reproduction:** Start a workflow for an encounter whose intake chief_complaint contains 'C. difficile'; compare provider raw content (diag-provider-cdiff.json) with documentation_draft.sections.
- **Evidence:** `evidence/live/diag-provider-cdiff.json`; `evidence/live/diag-provider-inject.json`; `evidence/live/probe-b-results.json (B1, B2)`; `browser: encounter page shows corrupted subjective`
- **Impact:** Core value proposition (AI-drafted documentation) delivers empty or semantically corrupted content; clinicians must rewrite everything; corrupted text could be finalized.
- **Recommended fix:** Replace the hand-rolled splitter with an abbreviation-aware sentence segmenter (or claim-level spans returned by the model as structured items); validate claims against claimed_facts/source ids rather than re-parsing prose; never emit a partial sentence — withhold the whole sentence. Add a golden regression set of real draft outputs.
- **Dependencies:** AUD-023 (model-in-loop evaluation)
- **Estimated effort:** 32 h
- **Acceptance criteria:** On a 30-case synthetic set, ≥95% of record-supported facts present in raw output survive grounding; 0 cases produce truncated tokens; C. difficile / Dr. / e.g. cases pass.
- **Required regression tests:** Unit tests for split_claims with abbreviations; replay tests using captured raw provider outputs; end-to-end workflow test asserting chief complaint survives.
- **Source refs:** Auditor runtime, AI-18

## AUD-002

### Retrieved hospital protocols never reach the generated document (no citations in any live draft)

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** DESIGN-GAP · **Component:** AI documentation / RAG (FR-003, FR-004)
- **Affected files:** `backend/app/llm/prompts.py (documentation prompt)`; `backend/app/llm/grounding.py`; `backend/app/services/documentation_agent.py:93-143`
- **Current behaviour:** The correct SOP is retrieved at rank 1, but every live draft has citation_ids=[] in all sections; Assessment and Plan are forced to 'clinician_required'. Retrieved knowledge has no observable influence on the stored document.
- **Expected behaviour:** FR-004: 'output includes visible source citations for every clinical claim'; FR-003 passages flow into the draft with citations.
- **Root cause:** Prompt/schema design forbids model content in Assessment/Plan (correct for diagnosis/treatment safety) but provides no protocol-guidance section, so there is no place where knowledge passages can be cited.
- **Reproduction:** Run any workflow; inspect documentation_draft.sections[*].citation_ids.
- **Evidence:** `evidence/live/probe-b-results.json`; `evidence/live/diag-provider-cdiff.json`
- **Impact:** The RAG subsystem (largest AI investment) does not contribute to the user-visible output; FR-003/FR-004 acceptance cannot pass.
- **Recommended fix:** Add an explicit 'Relevant hospital protocol' section (non-diagnostic, quotes/cites SOP steps), require citation_ids from the retrieved set, validate them in CitationGroundingValidator, and render them in the UI.
- **Dependencies:** AUD-001, AUD-003
- **Estimated effort:** 40 h
- **Acceptance criteria:** For encounters with an on-topic SOP, ≥90% of drafts contain ≥1 valid citation to a retrieved chunk; 0 citations to non-retrieved chunk ids.
- **Required regression tests:** Citation validation unit tests; live/replay evaluation cases with expected citations.
- **Source refs:** Auditor runtime, AI-06

## AUD-003

### No retrieval relevance threshold: off-topic queries always return evidence_found=true

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** RAG retrieval (FR-003)
- **Affected files:** `backend/app/rag/hybrid.py:105,121`
- **Current behaviour:** 'chemotherapy leukemia pacemaker MRI' returns 3–5 passages with evidence_found=true and cross-encoder scores ≈ -11.2 (relevant hits score +6.9). Ankle-sprain encounter retrieved hypoglycemia/fall-prevention protocols as evidence.
- **Expected behaviour:** FR-003: 'Given a query with no matching protocol … the system explicitly states no guideline was found'.
- **Root cause:** evidence_found = bool(passages); no score floor on rerank or fusion scores.
- **Reproduction:** POST /api/v1/knowledge/retrieve {query:'chemotherapy leukemia pacemaker MRI'} and inspect retrieval_metadata.evidence_found and rerank_score.
- **Evidence:** `evidence/live/probe-a-results.json (A4.rag_negative)`; `evidence/live/durability.json (b2_knowledge)`
- **Impact:** Irrelevant protocols are presented as source evidence; the no-guideline path is unreachable.
- **Recommended fix:** Apply a calibrated rerank-score threshold (e.g. > 0 for ms-marco MiniLM, tuned on a labelled set with negatives); set evidence_found from post-threshold results; surface 'No relevant guideline found'.
- **Dependencies:** AUD-023 (negative evaluation set)
- **Estimated effort:** 16 h
- **Acceptance criteria:** On ≥20 negative queries, ≥95% return evidence_found=false; golden Recall@3 stays ≥0.95.
- **Required regression tests:** Negative retrieval tests; threshold calibration test.
- **Source refs:** AI-03

## AUD-004

### Provider lease leak: one LLM timeout permanently locks the user out of all AI features and fails /ready

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** LLM usage controls
- **Affected files:** `backend/app/core/traffic.py:200-231,286-304`; `backend/app/llm/client.py:139-153`; `backend/app/api/v1/endpoints/health.py:16-31`
- **Current behaviour:** A timeout/connection error marks the lease uncertain forever; reserve_provider counts all leases. In the audit store one timeout produced 429 on the same request's retry, 429 for that doctor on a healthy instance 75 s later ('Try again in 60 seconds' is false), and /ready=503. The developer store already holds 3 uncertain leases since 2026-11-04/18 (3 of 4 global slots).
- **Expected behaviour:** Stale/uncertain leases expire or are reconciled automatically; readiness reflects service health, not historic accounting.
- **Root cause:** No expiry for uncertain leases; readiness fails on any uncertain/expired lease; connect errors (nothing sent) are also treated as uncertain.
- **Reproduction:** Run backend with LLM_TIMEOUT_SECONDS=0.05, start a workflow, then call /ready and start another workflow as the same user.
- **Evidence:** `evidence/live/lease-lockout-demo.json`; `evidence/COMMAND_LOG.md (#15)`
- **Impact:** Self-inflicted denial of service of all AI features; container healthcheck marks the API unhealthy indefinitely.
- **Recommended fix:** Expire uncertain leases after lease_seconds (still charging the credit), treat ConnectError as terminal, exclude expired leases from concurrency counts, and make /ready report degraded AI capacity instead of failing.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** After a forced timeout the user regains AI access ≤ lease_seconds; /ready stays 200 with an 'ai_capacity' field.
- **Required regression tests:** Traffic-control unit tests with fake clock; integration test with forced timeout.
- **Source refs:** BE-03, AI-01

## AUD-005

### Provider rate limits/transient errors: immediate retries, Retry-After ignored, inconsistent 500 vs 503

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** LLM client / workflow API
- **Affected files:** `backend/app/llm/structured.py:111-129`; `backend/app/services/workflow_orchestration_service.py (start error mapping)`
- **Current behaviour:** 6 of 31 live provider attempts failed (provider 429); three retries were spent within ~2 s; workflow start returned a generic 500 'workflow_execution_failed' while resume returned 503 'llm_rate_limited' for the same cause; regeneration failed.
- **Expected behaviour:** Exponential backoff with jitter honouring Retry-After; typed 503/429 to clients; workflow remains resumable.
- **Root cause:** Backoff only for HTTP 503; typed LLM errors collapsed into WorkflowExecutionError on start.
- **Reproduction:** Issue 3 workflow starts in quick succession on a rate-limited provider account.
- **Evidence:** `evidence/live/backend-live-llm.log (llm.provider events)`; `evidence/live/probe-a-results.json (A3)`; `evidence/live/probe-b-results.json (B2.reject_regenerate, B3)`
- **Impact:** Demo/production reliability of the core AI path is poor under ordinary provider limits.
- **Recommended fix:** Implement backoff (respect Retry-After, cap total wait), map LlmRateLimitError/LlmNotConfigured to 503 with Retry-After everywhere, and add a circuit breaker.
- **Dependencies:** AUD-004
- **Estimated effort:** 12 h
- **Acceptance criteria:** With a provider returning 429 twice then 200, the workflow succeeds; with persistent 429 the client gets 503 + Retry-After.
- **Required regression tests:** Mock-transport tests for 429/503/timeout sequences on start and resume.
- **Source refs:** AI-07, AI-17, AI-10

## AUD-006

### Unauthenticated self-registration creates active doctor accounts; weak passwords accepted

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Authentication
- **Affected files:** `backend/app/api/v1/endpoints/auth.py:17-25`; `backend/app/services/auth_service.py:35-39`; `backend/app/security/password.py:27`; `backend/app/core/traffic_middleware.py:87`
- **Current behaviour:** POST /auth/register without a token returned 201 for new doctors; password 'password' accepted (min length 8 only); registration is in the 300/min bucket, not the login bucket.
- **Expected behaviour:** Clinician accounts are provisioned or approved by an administrator/IdP; strong password policy; registration throttled.
- **Root cause:** Phase-1 open registration was never closed; policy enforces length only.
- **Reproduction:** curl -X POST /api/v1/auth/register -d '{email,password:"password",role:"doctor"}'
- **Evidence:** `evidence/live/probe-a-results.json (A1)`
- **Impact:** Anyone reaching the API can create clinician identities that appear in admin doctor pickers; CPU drain via bcrypt.
- **Recommended fix:** Remove public registration (admin-only invite or IdP/SSO per NFR-006); add breached/common-password check; throttle with login bucket.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** Unauthenticated register returns 401/404; admin invite flow tested; 'password' rejected.
- **Required regression tests:** API tests for register authZ and password policy.
- **Source refs:** BE-01, BE-21

## AUD-007

### Audit trail gaps: access denials, reads, downloads and AI/retrieval calls are not recorded; no export

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Audit (FR-002, FR-008)
- **Affected files:** `backend/app/services/pre_visit_summary_service.py:262-276`; `backend/app/services/patient_intake_service.py:644-671`; `backend/app/api/v1/endpoints/patient_files.py:146-169`; `backend/app/services/patient_access.py`; `backend/app/api/v1/endpoints/audit_events.py:26-50`
- **Current behaviour:** Doctor 2 probing doctor 1's patient/encounter produced no *.access_denied events; reading a pre-visit summary and downloading a file wrote no access event (only patient_file.uploaded); LLM/retrieval executions are not audited individually; audit API has filters but no export.
- **Expected behaviour:** FR-002: denial recorded; FR-008: every retrieval, generated output, tool call; admin can query/filter/export.
- **Root cause:** Read-path audit rows are added to sessions that are never committed; denial enums exist but the 404 path does not write them; no export endpoint.
- **Reproduction:** As doctor B GET /patients/{A's patient}; then GET /audit-events as admin.
- **Evidence:** `evidence/live/probe-a-results.json (A2.denial_audit_events = [])`; `evidence/live/probe-files.json (file_audit_actions)`; `evidence/live/probe-b-results.json (B6.read_audit = [])`
- **Impact:** Must-have FR-008 not met; access monitoring for PHI impossible.
- **Recommended fix:** Commit read audits in their own transaction; write denial events before returning 404; add AI execution events (agent, prompt version, model, latency, outcome); add CSV/JSON export with filters.
- **Dependencies:** —
- **Estimated effort:** 24 h
- **Acceptance criteria:** Each listed action yields exactly one audit row; export returns filtered CSV.
- **Required regression tests:** Integration tests per event type (with real commit boundaries, not shared-session fixture).
- **Source refs:** BE-02, FR-008

## AUD-008

### Identifiable patient data (full name, DOB, all intake fields) is sent to an external LLM provider

- **Severity:** P1 · **Confidence:** Confirmed by code reading · **Type:** DESIGN-GAP · **Component:** Privacy / AI
- **Affected files:** `backend/app/services/documentation_agent.py:102-143`; `backend/app/services/knowledge_retrieval_agent.py:116-131`
- **Current behaviour:** Documentation prompts (~4k tokens observed live) contain name, DOB and full intake; the retrieval-query prompt includes DOB.
- **Expected behaviour:** Data minimisation: only fields needed for generation; pseudonymised identifiers; provider with BAA/DPA for any PHI.
- **Root cause:** Prompt builders serialise whole records.
- **Reproduction:** Inspect prompt payload in documentation_agent._authorized_data_blocks.
- **Evidence:** `working-notes/ai_rag_static_review.md (AI-04)`; `evidence/live/diag-provider-*.json (prompt_tokens)`
- **Impact:** Regulatory/privacy blocker for any real-patient use.
- **Recommended fix:** Strip direct identifiers, age-band DOB, add an allow-list of prompt fields, and log a per-call data-category manifest.
- **Dependencies:** —
- **Estimated effort:** 16 h
- **Acceptance criteria:** Prompt snapshot tests show no name/DOB/phone/email.
- **Required regression tests:** Prompt-content tests.
- **Source refs:** AI-04

## AUD-009

### All browser logins share one rate-limit bucket (the Next.js server IP)

- **Severity:** P1 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Frontend BFF / auth
- **Affected files:** `frontend/app/api/auth/login/route.ts:31-37`; `backend/app/core/traffic_middleware.py:86-93`; `backend/app/core/config.py:178-179`
- **Current behaviour:** The BFF does not forward the client IP and the backend trusts no proxy, so 10 failed logins/min from anyone lock out every user (backend 10/min throttle verified live: attempts 11-12 → 429).
- **Expected behaviour:** Per-client throttling behind a trusted proxy.
- **Root cause:** Missing X-Forwarded-For forwarding + TRAFFIC_TRUSTED_PROXIES configuration.
- **Reproduction:** Send 11 bad logins through /api/auth/login, then log in as a different user.
- **Evidence:** `evidence/live/probe-a-results.json (A12)`; `working-notes/frontend_static_review.md (FE-01)`
- **Impact:** Trivial denial of service of authentication in any deployment.
- **Recommended fix:** Forward client IP from the BFF, configure trusted proxy CIDRs, add per-account lockout with backoff.
- **Dependencies:** —
- **Estimated effort:** 6 h
- **Acceptance criteria:** Bad logins from client A do not block client B.
- **Required regression tests:** BFF + backend integration test with two client IPs.
- **Source refs:** FE-01

## AUD-010

### Pre-visit summary displays claims its own grounding marked unverifiable; UI calls it 'grounded'

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** AI pre-visit summary
- **Affected files:** `backend/app/services/pre_visit_summary_service.py:185-201`; `frontend/components/pre-visit/SummaryNarrative.tsx:39-44`
- **Current behaviour:** Narrative/sections show medication and allergy while the same payload lists both as dropped_claims verdict 'unverifiable', and gaps say current_medications/known_allergies 'not_asked'; chief complaint absent.
- **Expected behaviour:** Narrative contains only grounded claims; gaps consistent with displayed facts.
- **Root cause:** Section text, provenance and citations from the model are stored unvalidated; only claimed facts are checked.
- **Reproduction:** POST /api/v1/pre-visit-summaries for a patient with an intake record.
- **Evidence:** `evidence/live/probe-b-results.json (B6.pre_visit_summary)`
- **Impact:** Misleading AI output presented as grounded.
- **Recommended fix:** Build narrative from verified claims only; reconcile gaps with displayed facts; change UI wording.
- **Dependencies:** AUD-001
- **Estimated effort:** 16 h
- **Acceptance criteria:** No displayed fact appears in dropped_claims; consistency test passes.
- **Required regression tests:** Service tests on captured outputs.
- **Source refs:** AI-02

## AUD-011

### 1,303 DB-backed backend tests are never executed in CI; orphaned security test; one invalid concurrency test

- **Severity:** P1 · **Confidence:** Runtime-confirmed · **Type:** TEST-GAP · **Component:** Testing / CI
- **Affected files:** `backend/offline-tests.json`; `.github/workflows/ci.yml`; `backend/phase12_e2e/ephemeral_environment.py:267-284`; `backend/tests/test_traffic_integration.py:48-135`; `backend/tests/security_adversarial/test_instruction_workflow.py`
- **Current behaviour:** Only 49 of 145 tests/ files are in the offline manifest; acceptance suites add ~6 more. The other 96 files (auth, RBAC, patients, encounters, billing, intake, idempotency, audit…) ran in this audit: 1,295 pass, 2 fail, 6 skip. test_traffic_integration's 'concurrent' race binds both sessions to one shared connection and fails deterministically (test defect; product replays correctly over real connections). test_instruction_workflow needs phase12 fixtures + RAG and passes only when run that way.
- **Expected behaviour:** Every test in the repository runs in a mandatory CI job with real dependencies.
- **Root cause:** Stage-2 hardening replaced the legacy fixture lifecycle with a receipt guard but never added the legacy files to an ephemeral suite.
- **Reproduction:** python <harness> (scratchpad legacy_db_tests.py) — see 11_TESTING_AND_COVERAGE_REPORT.md
- **Evidence:** `evidence/legacy-db/legacy-db.xml`; `evidence/legacy-db-reruns/traffic-reruns.log`; `evidence/acceptance/*`
- **Impact:** Regressions in core CRUD/auth/RBAC paths can merge undetected (e.g. the uncommitted intake change's tests were not in CI).
- **Recommended fix:** Add a 'legacy-db' suite to ephemeral_environment and CI; fix the shared-connection test to use an engine-bound factory; move the instruction test into the connected suite; fail CI if any test file is unselected.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** CI executes ≥2,900 backend tests with 0 unselected files.
- **Required regression tests:** Meta-test that every test file belongs to a suite.
- **Source refs:** Auditor runtime

## AUD-038

### Production platform prerequisites absent (deployment target, TLS, SSO/MFA, monitoring, automated backups, DR)

- **Severity:** P1 · **Confidence:** Confirmed by code reading · **Type:** MISSING · **Component:** DevOps / NFR-003,005,006,010-014
- **Affected files:** `docker-compose.yml`; `compose.stage4.yml`; `docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md`
- **Current behaviour:** Only local Compose stacks exist; AWS ap-south-1/Cognito selected on paper but no IaC; no TLS termination, no at-rest encryption config, no SSO/MFA, no alerting/dashboards, backups are manual procedures; agents not independently deployable.
- **Expected behaviour:** Deployed, monitored, recoverable environment meeting NFRs.
- **Root cause:** Project scope was academic/local.
- **Reproduction:** —
- **Evidence:** `RELEASE_SCOPE.md`; `docs/mf45-*.md`
- **Impact:** Cannot be operated in production.
- **Recommended fix:** IaC (Terraform/CDK), managed Postgres with PITR, OpenSearch/Qdrant managed or HA, Cognito OIDC, ALB TLS, CloudWatch/OTel, runbooks, DR drills.
- **Dependencies:** AUD-028, AUD-036
- **Estimated effort:** 240 h
- **Acceptance criteria:** Staging environment passes NFR checklist and restore drill.
- **Required regression tests:** Infra tests, DR drill.
- **Source refs:** NFR

## AUD-012

### Payment can be recorded on a voided invoice (void/payment race)

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Billing
- **Affected files:** `backend/app/services/billing_service.py:179-203`
- **Current behaviour:** 1 of 8 concurrent void+payment races ended with status=void and amount_paid=1000; DB shows 1 payment on a void invoice; UI renders 'void' with balance due $40.
- **Expected behaviour:** Void and payment serialize on the invoice row; payments rejected on void invoices.
- **Root cause:** void_invoice takes no row lock (record_payment does).
- **Reproduction:** Concurrently POST /invoices/{id}/void and /payments.
- **Evidence:** `evidence/live/probe-a-results.json (A8.void_vs_payment_race)`; `browser screenshot of INV-000009`
- **Impact:** Financial data integrity (billing is out of PRGD scope but shipped).
- **Recommended fix:** SELECT … FOR UPDATE in void_invoice; DB CHECK/trigger preventing payments on void invoices.
- **Dependencies:** —
- **Estimated effort:** 4 h
- **Acceptance criteria:** 1,000 concurrent race iterations produce 0 payments on void invoices.
- **Required regression tests:** Concurrency integration test.
- **Source refs:** BE-06

## AUD-013

### Cross-patient encounter references accepted; nonexistent encounter → 500

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Appointments / proposals / summaries
- **Affected files:** `backend/app/services/appointment_service.py:120`; `backend/app/services/clinical_proposal_service.py`; `backend/app/services/pre_visit_summary_service.py`
- **Current behaviour:** Appointment for patient 1 linked to patient 2's encounter returned 201; a random encounter_id returned 500 database_constraint_violation.
- **Expected behaviour:** 422/404 when encounter does not belong to patient.
- **Root cause:** encounter_id not validated against patient_id.
- **Reproduction:** POST /appointments with foreign encounter_id.
- **Evidence:** `evidence/live/probe-a-results.json (A7)`
- **Impact:** Corrupted clinical linkage; 5xx noise.
- **Recommended fix:** Validate encounter ownership in services; map FK violations to 404/422.
- **Dependencies:** —
- **Estimated effort:** 6 h
- **Acceptance criteria:** Foreign/nonexistent encounter rejected with 4xx.
- **Required regression tests:** API tests.
- **Source refs:** BE-05

## AUD-014

### Detail pages render another patient's record under the wrong patient context

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Frontend
- **Affected files:** `frontend/app/dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx`; `…/medications/[recordId]/page.tsx`; `…/counselling/[sessionId]/page.tsx`
- **Current behaviour:** Patient 1's invoice rendered under /dashboard/patients/{patient2}/billing/{invoice} with patient 2's tabs.
- **Expected behaviour:** 404 when record.patient_id ≠ URL patientId.
- **Root cause:** Pages fetch by record id without comparing ownership.
- **Reproduction:** Navigate to a mismatched URL as admin.
- **Evidence:** `browser evidence (audit run)`; `working-notes/frontend_static_review.md (FE-02)`
- **Impact:** Wrong-patient display risk; actions (record payment) taken in wrong context.
- **Recommended fix:** Compare ids server-side and notFound().
- **Dependencies:** —
- **Estimated effort:** 3 h
- **Acceptance criteria:** Mismatched URLs return 404.
- **Required regression tests:** Page tests.
- **Source refs:** FE-02

## AUD-015

### Administrators (non-clinicians) can decide clinical proposals and reject workflows

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Authorization (FR-007)
- **Affected files:** `backend/app/services/clinical_proposal_decision_service.py`; `backend/app/services/workflow_orchestration_service.py (resume reject)`
- **Current behaviour:** Admin decision on a clinical proposal returned 200 (unassigned doctor correctly 404).
- **Expected behaviour:** Only the assigned doctor may make clinical decisions (FR-007: deny admin clinical approval).
- **Root cause:** Decision services check access scope, not clinical role.
- **Reproduction:** Admin POST /clinical-proposals/{id}/decision.
- **Evidence:** `evidence/live/probe-b-results.json (B7.admin_decides_proposal)`
- **Impact:** Clinical accountability violated.
- **Recommended fix:** Require doctor role + assignment for clinical decisions.
- **Dependencies:** —
- **Estimated effort:** 4 h
- **Acceptance criteria:** Admin gets 403.
- **Required regression tests:** RBAC tests.
- **Source refs:** BE-11, AI-23

## AUD-016

### Unvalidated Idempotency-Key / X-Correlation-ID headers: 500s and forgeable audit correlation

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** API / audit
- **Affected files:** `backend/app/dependencies/ (get_idempotency_key)`; `backend/app/core/middleware.py`
- **Current behaviour:** 400-char Idempotency-Key → 500 internal_server_error; client-supplied X-Correlation-ID echoed and stored.
- **Expected behaviour:** 422 for invalid keys; server-generated correlation ids (client value logged separately).
- **Root cause:** No length/charset validation before DB insert.
- **Reproduction:** POST /patients with a 400-char Idempotency-Key.
- **Evidence:** `evidence/live/probe-a-results.json (A5)`
- **Impact:** 5xx noise; audit context can be spoofed.
- **Recommended fix:** Validate headers (≤64 chars, [A-Za-z0-9-_]); generate correlation ids server-side.
- **Dependencies:** —
- **Estimated effort:** 4 h
- **Acceptance criteria:** Oversized headers → 422.
- **Required regression tests:** Header validation tests.
- **Source refs:** BE-09

## AUD-017

### No browser security headers, no CSRF/Origin checks on BFF mutations

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** MISSING · **Component:** Frontend security
- **Affected files:** `frontend/next.config.mjs`; `frontend/lib/api-proxy.ts:43-55,93-101`
- **Current behaviour:** Responses carry only X-Powered-By: Next.js (no CSP, X-Frame-Options, nosniff, Referrer-Policy, HSTS); mutating BFF routes rely solely on SameSite=Lax.
- **Expected behaviour:** Strict security headers; Origin/Referer validation or CSRF tokens.
- **Root cause:** Not configured.
- **Reproduction:** curl -I http://127.0.0.1:3765/login
- **Evidence:** `COMMAND_LOG / live header probe`; `working-notes/frontend_static_review.md (FE-03, FE-07, FE-09)`
- **Impact:** Clickjacking/XSS impact amplification; CSRF exposure if SameSite assumptions break.
- **Recommended fix:** Add headers() in next.config, CSP with nonces, Origin check middleware for BFF POST/PATCH/DELETE.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** Security header scan passes; cross-origin POST rejected.
- **Required regression tests:** Header and CSRF tests.
- **Source refs:** FE-03, FE-07, FE-09

## AUD-018

### File uploads trust the client content-type; blob writes not atomic with the DB

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Patient files
- **Affected files:** `backend/app/api/v1/endpoints/patient_files.py:56-110`; `backend/app/services/file_storage.py`
- **Current behaviour:** A Windows executable (MZ header) declared application/pdf was accepted (201); .exe declared as executable correctly rejected; delete removes bytes before the row commit.
- **Expected behaviour:** Magic-byte validation, malware scanning hook, atomic storage semantics.
- **Root cause:** Allow-list compares declared MIME only.
- **Reproduction:** Upload b'MZ…' as x.pdf.
- **Evidence:** `evidence/live/probe-files.json`
- **Impact:** Malicious file storage/distribution risk; orphan PHI files.
- **Recommended fix:** Sniff magic bytes, quarantine/AV scan, write-then-commit with compensating cleanup.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** MZ-as-PDF rejected.
- **Required regression tests:** Upload validation tests.
- **Source refs:** BE-07, FE-11

## AUD-019

### No global request-body limit; bodies parsed before authentication

- **Severity:** P2 · **Confidence:** Suspected · **Type:** BUG · **Component:** API hardening
- **Affected files:** `backend/app/core/payload_limits.py`; `backend/app/main.py`
- **Current behaviour:** Static analysis of FastAPI 0.162 shows multipart/JSON bodies are read before dependencies run; runtime check of a 27 MB unauthenticated upload returned 401 in 0.19 s (inconclusive).
- **Expected behaviour:** Reject oversized/unauthenticated bodies before buffering.
- **Root cause:** Only clinical routes have payload limits.
- **Reproduction:** Stream 1 GB unauthenticated multipart.
- **Evidence:** `working-notes/backend_core_static_review.md (BE-08)`; `evidence/live/probe-a-results.json (A9)`
- **Impact:** Potential memory/disk exhaustion.
- **Recommended fix:** ASGI body-size limit + reverse-proxy client_max_body_size.
- **Dependencies:** —
- **Estimated effort:** 4 h
- **Acceptance criteria:** Unauthenticated 100 MB request rejected before buffering.
- **Required regression tests:** Load test.
- **Source refs:** BE-08

## AUD-020

### Prompt data delimiters are not escaped; injected delimiters leak into stored drafts

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** AI safety
- **Affected files:** `backend/app/llm/prompts.py:130-131`
- **Current behaviour:** Injection text containing <<<END_DATA>>>/<<<BEGIN_DATA>>> was copied into the model output; the stored draft contains '<<<BEGIN_DATA>>>'. The model did not follow the injected instruction (no HIV/morphine in assessment/plan; n=1).
- **Expected behaviour:** Untrusted text cannot terminate a data block; delimiter tokens never appear in stored output.
- **Root cause:** No escaping/encoding of untrusted content.
- **Reproduction:** Intake chief_complaint with delimiter + override text.
- **Evidence:** `evidence/live/diag-provider-inject.json`
- **Impact:** Prompt-injection surface; artifacts in clinical documents.
- **Recommended fix:** JSON-encode data blocks or use random per-request delimiters; strip control tokens from output.
- **Dependencies:** AUD-023
- **Estimated effort:** 6 h
- **Acceptance criteria:** Adversarial suite of ≥20 injections: 0 delimiter leaks, 0 instruction-following.
- **Required regression tests:** Injection regression set (live/replay).
- **Source refs:** AI-08

## AUD-021

### Knowledge ingestion has no cross-store consistency or version retirement; citations not reproducible

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** DESIGN-GAP · **Component:** RAG ingestion
- **Affected files:** `backend/app/rag/ingestion.py:90-106`; `backend/app/rag/ids.py:14-20`
- **Current behaviour:** Re-ingest deletes only the same version before embedding; old versions stay retrievable; no rollback on single-store failure; chunk ids not content-addressed; cited text not snapshotted.
- **Expected behaviour:** Atomic versioned index swap; citations reproducible.
- **Root cause:** Ingestion written for a static synthetic corpus.
- **Reproduction:** Ingest v1, edit doc to v2, ingest, query.
- **Evidence:** `working-notes/ai_rag_static_review.md (AI-05, AI-06)`
- **Impact:** Stale/contradictory protocol retrieval.
- **Recommended fix:** Blue/green collections+indices with alias swap; content hashes; snapshot cited passages with document revision.
- **Dependencies:** —
- **Estimated effort:** 24 h
- **Acceptance criteria:** After v2 ingest no v1 chunk retrievable; failure leaves previous alias intact.
- **Required regression tests:** Ingestion integration tests.
- **Source refs:** AI-05, AI-06

## AUD-022

### Intake LLM extraction can fill/overwrite other required fields; verbatim fallback unlabeled

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** AI intake (FR-001)
- **Affected files:** `backend/app/services/intake_questioning.py:145-185`; `backend/app/services/patient_intake_service.py:567`
- **Current behaviour:** Extraction output may set fields other than the asked one, so allergy/medication questions can be skipped; uncommitted-change fallback stores whole answer text unlabeled.
- **Expected behaviour:** Only the targeted field updated; provenance of fallback values marked.
- **Root cause:** No per-field verification.
- **Reproduction:** Answer an onset question with allergy text.
- **Evidence:** `working-notes/ai_rag_static_review.md (AI-09)`
- **Impact:** Missed safety-critical intake data.
- **Recommended fix:** Restrict updates to targeted field unless confirmed; label verbatim values.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** Cross-field answers do not mark other fields complete.
- **Required regression tests:** Intake unit tests.
- **Source refs:** AI-09

## AUD-023

### AI evaluation mostly scores hand-written fixtures; no negative retrieval set; prompts changed without version bump

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** TEST-GAP · **Component:** AI evaluation
- **Affected files:** `backend/app/evaluation/**`; `backend/data/knowledge/golden/dataset.json`; `backend/app/llm/prompts.py`
- **Current behaviour:** 223 of 233 eval cases score authored candidates; golden retrieval set is 15 positive queries; the last stored live run used a different provider/model; commit 6244887 changed prompts without bumping versions.
- **Expected behaviour:** Model-in-the-loop evaluation with negatives, regression gates in CI on replayed outputs, clinician-reviewed set.
- **Root cause:** Evaluation designed for offline determinism.
- **Reproduction:** Inspect dataset composition.
- **Evidence:** `working-notes/ai_rag_static_review.md (AI-14, AI-15)`; `evidence/live/rag-golden-eval-k*.txt`
- **Impact:** Quality regressions like AUD-001 go undetected.
- **Recommended fix:** Capture live outputs into a replay corpus; add negative queries; bump prompt versions on any text change (lint rule).
- **Dependencies:** —
- **Estimated effort:** 40 h
- **Acceptance criteria:** Eval gate fails on AUD-001 regression.
- **Required regression tests:** Replay evaluation in CI.
- **Source refs:** AI-14, AI-15

## AUD-024

### Divergent patient-authorization rules; patient history exposes other doctors' finalized notes

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Authorization
- **Affected files:** `backend/app/services/patient_service.py:97-110`; `backend/app/services/patient_access.py:74-85`; `backend/app/services/patient_history_service.py:105`
- **Current behaviour:** get_patient requires an assigned encounter; PatientAccessService also accepts an appointment; history queries any doctor's encounters.
- **Expected behaviour:** One authorization policy used everywhere.
- **Root cause:** Duplicated policy logic.
- **Reproduction:** Doctor with only an appointment reads history.
- **Evidence:** `working-notes/backend_core_static_review.md (BE-04)`
- **Impact:** Inconsistent PHI exposure.
- **Recommended fix:** Centralise policy; decide (ADR-S0-001) and test.
- **Dependencies:** —
- **Estimated effort:** 10 h
- **Acceptance criteria:** Policy matrix tests.
- **Required regression tests:** RBAC matrix tests.
- **Source refs:** BE-04

## AUD-025

### Configuration fails open when APP_ENV is unset

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Configuration
- **Affected files:** `backend/app/core/config.py:120-135,250-320`
- **Current behaviour:** Default APP_ENV=development accepts the public default JWT secret; CORS origins unvalidated; llm_api_key lacks repr=False.
- **Expected behaviour:** Fail closed unless explicitly development.
- **Root cause:** Development default.
- **Reproduction:** Start with no APP_ENV.
- **Evidence:** `working-notes/backend_core_static_review.md (BE-13)`
- **Impact:** Forgeable JWTs if misdeployed.
- **Recommended fix:** Default to production; require explicit dev flag; repr=False on all secrets.
- **Dependencies:** —
- **Estimated effort:** 3 h
- **Acceptance criteria:** Unset APP_ENV refuses default secret.
- **Required regression tests:** Config tests.
- **Source refs:** BE-13

## AUD-026

### LLM calls run inside open DB transactions holding advisory locks; checkpoint/domain writes not atomic

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** DESIGN-GAP · **Component:** Orchestration reliability
- **Affected files:** `backend/app/services/workflow_orchestration_service.py`
- **Current behaviour:** Generation (≈2–38 s observed) runs while a transaction/advisory lock is held.
- **Expected behaviour:** Short transactions; outbox/saga for checkpoint + domain writes.
- **Root cause:** Synchronous design.
- **Reproduction:** Start concurrent workflows.
- **Evidence:** `working-notes/backend_core_static_review.md (BE-15)`
- **Impact:** Connection pool exhaustion and lock contention under load.
- **Recommended fix:** Move provider calls outside transactions; idempotent persistence step.
- **Dependencies:** AUD-027
- **Estimated effort:** 24 h
- **Acceptance criteria:** No DB transaction spans a provider call.
- **Required regression tests:** Concurrency tests.
- **Source refs:** BE-15

## AUD-027

### RAG retrieval is CPU-bound in-process: ~0.8 req/s, p95 12.6 s at 10 concurrent

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** DESIGN-GAP · **Component:** Performance (NFR-001/002)
- **Affected files:** `backend/app/rag/embeddings.py`; `backend/app/rag/reranker.py`; `backend/app/core/traffic.py (per-request fsync)`
- **Current behaviour:** Sequential retrieval p50 1.4 s/p95 1.8 s; concurrency 5 → p95 7.1 s; concurrency 10 → p95 12.6 s; throughput flat at 0.7–0.9 req/s. Traffic controls halve health throughput (488 → 242 req/s).
- **Expected behaviour:** NFR-001 p95 ≤ 2 s retrieval under target load; NFR-002 ≥500 concurrent encounters.
- **Root cause:** Embedding + cross-encoder run synchronously in the API process.
- **Reproduction:** perf-pooled.json harness.
- **Evidence:** `evidence/live/perf-pooled.json`
- **Impact:** Cannot scale beyond a handful of users.
- **Recommended fix:** Separate model-serving worker (batching, GPU/ONNX), async endpoints, cache query embeddings, horizontal workers; move quota store to Redis/Postgres.
- **Dependencies:** AUD-026
- **Estimated effort:** 60 h
- **Acceptance criteria:** p95 ≤ 2 s at 50 concurrent retrievals.
- **Required regression tests:** Load tests in CI (k6/Locust).
- **Source refs:** BE-27, Auditor runtime

## AUD-028

### Observability: logs drop message text and stack traces; provider failures lack status; metrics per-process and public

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** MISSING · **Component:** Observability (NFR-011/012)
- **Affected files:** `backend/app/core/logging.py`; `backend/app/core/observability.py`; `backend/app/api/v1/endpoints/health.py:34-49`
- **Current behaviour:** Live logs show events like {event:'application.log'} with no message; provider failures carry only error_category; /metrics and /knowledge/health are unauthenticated; no dashboards/alerts.
- **Expected behaviour:** Structured logs with safe message templates, exception traces (PHI-scrubbed), provider status codes; Prometheus/OTel export; alerting.
- **Root cause:** Privacy-first formatter discards all text.
- **Reproduction:** Inspect backend-live-llm.log.
- **Evidence:** `evidence/live/backend-live-llm.log`
- **Impact:** Production incidents cannot be diagnosed.
- **Recommended fix:** Adopt OpenTelemetry, allow-listed log fields, protected metrics endpoint.
- **Dependencies:** —
- **Estimated effort:** 24 h
- **Acceptance criteria:** A provider 429 is diagnosable from logs alone.
- **Required regression tests:** Logging tests.
- **Source refs:** BE-19, BE-20

## AUD-029

### Conflicting follow-up slot is rejected but no alternative slot is proposed

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** MISSING · **Component:** Workflow actions (FR-006)
- **Affected files:** `backend/app/services/workflow_action_service.py`; `backend/app/workflow_actions/`
- **Current behaviour:** Action status 'failed' error appointment_overlap; no alternative returned.
- **Expected behaviour:** FR-006: 'conflicting slot is rejected and an alternative proposed'.
- **Root cause:** Not implemented.
- **Reproduction:** POST /workflows/{id}/actions with a busy slot.
- **Evidence:** `evidence/live/probe-b-results.json (B5)`
- **Impact:** Must-have acceptance criterion unmet.
- **Recommended fix:** Compute next free slots for the doctor and return them.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** Conflict response includes ≥1 valid alternative.
- **Required regression tests:** Action API tests.
- **Source refs:** FR-006

## AUD-030

### Frontend shows backend failures as empty states and loses error details

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Frontend UX
- **Affected files:** `frontend/components/ProgressiveQuestion.tsx:112-142`; `frontend/components/pre-visit/PreVisitCopilot.tsx:75-86,149-156`; `frontend/app/dashboard/page.tsx`
- **Current behaviour:** 5xx/429 render as 'No encounters'/'no further questions'; pre-visit failures say 'Nothing was saved' even when it may have committed.
- **Expected behaviour:** Distinct error states with retry.
- **Root cause:** Error/empty conflated.
- **Reproduction:** Exhaust quota then load dashboard.
- **Evidence:** `working-notes/frontend_static_review.md (FE-04, FE-05, FE-06, FE-13)`
- **Impact:** Clinicians may believe no data exists.
- **Recommended fix:** Explicit error components; correct messages.
- **Dependencies:** —
- **Estimated effort:** 10 h
- **Acceptance criteria:** Error states covered by tests.
- **Required regression tests:** Component tests.
- **Source refs:** FE-04, FE-05, FE-06, FE-13

## AUD-031

### Frontend types hand-written; tests mock fetch; no contract or browser E2E tests

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** TEST-GAP · **Component:** Frontend testing
- **Affected files:** `frontend/lib/types.ts`; `frontend/tests/**`
- **Current behaviour:** No OpenAPI-derived types; 13 test files cover transport/idempotency but no pages, route handlers, proxy.ts, CRUD forms or document workflow.
- **Expected behaviour:** Generated types + contract tests + Playwright E2E.
- **Root cause:** Not set up.
- **Reproduction:** —
- **Evidence:** `working-notes/frontend_static_review.md (FE-21)`
- **Impact:** Contract drift undetected.
- **Recommended fix:** openapi-typescript in CI; Playwright suite for 10 core journeys.
- **Dependencies:** —
- **Estimated effort:** 32 h
- **Acceptance criteria:** CI fails on contract drift; E2E covers core journeys.
- **Required regression tests:** Contract + E2E tests.
- **Source refs:** FE-21

## AUD-032

### Time-zone handling: counselling default time in UTC in a local input; server-rendered times unlabelled

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Frontend
- **Affected files:** `frontend/components/CounsellingSessionForm.tsx:61-63`
- **Current behaviour:** Default off by +5:30 in IST.
- **Expected behaviour:** Local or explicit zone.
- **Root cause:** Defaulting with toISOString().
- **Reproduction:** Open new counselling session in IST.
- **Evidence:** `working-notes/frontend_static_review.md (FE-08)`
- **Impact:** Wrong session times.
- **Recommended fix:** Use local formatting; label zones.
- **Dependencies:** —
- **Estimated effort:** 3 h
- **Acceptance criteria:** Default equals local now.
- **Required regression tests:** Component test with TZ.
- **Source refs:** FE-08

## AUD-033

### Patient/doctor pickers silently capped at 100 with no search

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Frontend
- **Affected files:** `frontend/components/AppointmentForm.tsx`; `frontend/app/dashboard/encounters/new`
- **Current behaviour:** Patient #101 cannot be selected.
- **Expected behaviour:** Searchable async picker.
- **Root cause:** limit=100 single fetch.
- **Reproduction:** Create 101 patients.
- **Evidence:** `working-notes/frontend_static_review.md (FE-10)`
- **Impact:** Feature breaks at small scale.
- **Recommended fix:** Typeahead search endpoint usage.
- **Dependencies:** —
- **Estimated effort:** 6 h
- **Acceptance criteria:** Any patient selectable.
- **Required regression tests:** Component test.
- **Source refs:** FE-10

## AUD-034

### Type checking covers 4 files; whole backend has 316 mypy errors in 85 files

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** TEST-GAP · **Component:** Code quality
- **Affected files:** `backend/pyproject.toml [tool.mypy]`
- **Current behaviour:** Configured gate passes (4 files); `mypy app` reports 316 errors (108 type-arg, 60 no-untyped-def, 43 arg-type, 25 attr-defined…).
- **Expected behaviour:** Strict typing for the whole package.
- **Root cause:** Incremental adoption stalled.
- **Reproduction:** mypy app --ignore-missing-imports
- **Evidence:** `evidence/backend-mypy-wholeapp.log`
- **Impact:** Latent type bugs (e.g. Result.rowcount attr errors).
- **Recommended fix:** Ratchet: expand files list per module; fix attr-defined/arg-type first.
- **Dependencies:** —
- **Estimated effort:** 40 h
- **Acceptance criteria:** mypy app clean in CI.
- **Required regression tests:** mypy gate.
- **Source refs:** Auditor runtime

## AUD-036

### Container images carry 108 HIGH advisories under a time-boxed engineering risk acceptance

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** MISSING · **Component:** Dependency security
- **Affected files:** `docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json`; `backend/Dockerfile`; `frontend/Dockerfile`
- **Current behaviour:** Prior hosted scan: 316 backend + 54 frontend advisory instances, 108 HIGH, 0 CRITICAL, accepted for synthetic engineering only until 2026-12-22. npm audit: 0 (re-verified). pip-audit not re-run in this audit (tool absent).
- **Expected behaviour:** No unremediated HIGH in production images.
- **Root cause:** Base image/OS/Python package lag.
- **Reproduction:** trivy image mediflow-api:ci
- **Evidence:** `reports/stage-2-engineering-gates/STAGE_2_FINAL_VERIFICATION.md §6`
- **Impact:** Production security blocker; acceptance expires.
- **Recommended fix:** Rebuild on current bases, upgrade torch/transformers stack, re-scan, shrink image.
- **Dependencies:** —
- **Estimated effort:** 24 h
- **Acceptance criteria:** 0 HIGH/CRITICAL in release images.
- **Required regression tests:** Trivy gate without risk ledger for production profile.
- **Source refs:** Stage 2 evidence

## AUD-039

### Database hardening gaps: TRUNCATE bypasses append-only audit; app connects as owner; 27 unindexed FKs

- **Severity:** P2 · **Confidence:** Runtime-confirmed · **Type:** BUG · **Component:** Database
- **Affected files:** `backend/alembic/versions/*audit*`; `backend/app/models/audit_event.py:42`
- **Current behaviour:** UPDATE/DELETE on audit_events blocked by trigger (verified) but TRUNCATE succeeded (rolled back); 27 foreign keys lack an index (e.g. audit_events.actor_id); runtime role owns tables.
- **Expected behaviour:** Least-privilege roles; TRUNCATE revoked/triggered; FK indexes.
- **Root cause:** Single owner role design.
- **Reproduction:** TRUNCATE audit_events as app role.
- **Evidence:** `live DB probe (07 report)`
- **Impact:** Audit tampering by app role; slow cascades/joins.
- **Recommended fix:** Separate migration/app roles; REVOKE TRUNCATE; BEFORE TRUNCATE trigger; add indexes.
- **Dependencies:** —
- **Estimated effort:** 10 h
- **Acceptance criteria:** App role cannot TRUNCATE/ALTER; FK index check passes.
- **Required regression tests:** DB policy tests.
- **Source refs:** BE-29

## AUD-042

### Proposal rationale not safety-checked; safety/unknown-kind failures surface as HTTP 500; silent evidence truncation

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** AI proposals / summaries
- **Affected files:** `backend/app/services/clinical_proposal_generator.py:87`; `backend/app/services/pre_visit_summary_generator.py:82`; `backend/app/services/proposal_validation.py`
- **Current behaviour:** Rationale text bypasses the assertion lexicon; violations → 500; evidence payloads cut mid-text without a marker.
- **Expected behaviour:** Typed 422/503; rationale validated; truncation marked.
- **Root cause:** Validation only on 'action'.
- **Reproduction:** —
- **Evidence:** `working-notes (AI-10, AI-11, AI-12)`
- **Impact:** Unsafe text or opaque failures.
- **Recommended fix:** Validate rationale; map errors; explicit truncation notes.
- **Dependencies:** —
- **Estimated effort:** 10 h
- **Acceptance criteria:** Unsafe rationale rejected; no 500s.
- **Required regression tests:** Generator tests.
- **Source refs:** AI-10, AI-11, AI-12

## AUD-049

### Proposal-generation contract not implemented (encounter_limit ignored, encounter_id not scoping evidence)

- **Severity:** P2 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** AI proposals
- **Affected files:** `backend/app/services/clinical_proposal_service.py`; `backend/app/schemas/clinical_proposal.py:401-411`
- **Current behaviour:** Request fields documented but ignored.
- **Expected behaviour:** Honour or remove fields.
- **Root cause:** Partial implementation.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-12)`
- **Impact:** Unbounded evidence; misleading API.
- **Recommended fix:** Implement scoping/limits.
- **Dependencies:** —
- **Estimated effort:** 4 h
- **Acceptance criteria:** Fields change evidence set.
- **Required regression tests:** Service tests.
- **Source refs:** BE-12

## AUD-035

### Documentation sprawl and drift (≈108k lines of reports/docs vs ≈63k lines of application code)

- **Severity:** P3 · **Confidence:** Runtime-confirmed · **Type:** ENHANCEMENT · **Component:** Documentation
- **Affected files:** `README.md`; `*_REPORT.md (root)`; `reports/**`; `docs/**`
- **Current behaviour:** 60+ root-level status reports from prior phases; README mixes historical phase narratives with current state; percentages and PASS claims refer to specific commits; canonical environment is Linux but dev host is Windows.
- **Expected behaviour:** One current README, ADRs, runbook; historical reports archived.
- **Root cause:** Agent-generated evidence accumulation.
- **Reproduction:** —
- **Evidence:** `evidence/../machine-readable/audit_coverage_summary.json`
- **Impact:** Onboarding cost; contradictory claims.
- **Recommended fix:** Archive historical reports under docs/history; single source of status.
- **Dependencies:** —
- **Estimated effort:** 16 h
- **Acceptance criteria:** README describes current system only.
- **Required regression tests:** Docs link check.
- **Source refs:** Auditor

## AUD-037

### Scope drift and dead paths: billing shipped though out of scope; MCP gateway unused; graph workflow_action node still a mock

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** DESIGN-GAP · **Component:** Architecture
- **Affected files:** `backend/app/services/billing_service.py`; `backend/app/mcp/**`; `backend/app/orchestration/mocks.py:93`
- **Current behaviour:** Billing (PRGD §32.2 out of scope) is a full module; MCP gateway has no production caller; LangGraph workflow_action node is MockWorkflowActionService (the real Action API is separate).
- **Expected behaviour:** Scope decision recorded; dead code removed or wired.
- **Root cause:** Feature accretion.
- **Reproduction:** —
- **Evidence:** `working-notes/ai_rag_static_review.md (AI-16)`; `UI text: 'The graph's mock node never writes clinical rows'`
- **Impact:** Maintenance burden; confusing architecture.
- **Recommended fix:** Decide scope (ADR); remove/flag unused modules.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** No mock nodes in production graph.
- **Required regression tests:** —
- **Source refs:** AI-16

## AUD-040

### Idempotency keys not scoped to caller and retained forever with PHI responses; GET endpoints write

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** API
- **Affected files:** `backend/app/services/idempotency_service.py`; `backend/app/models/idempotency_key.py`
- **Current behaviour:** Keys unique per (key, endpoint) only; response bodies stored indefinitely.
- **Expected behaviour:** Scope by user; TTL purge.
- **Root cause:** Design omission.
- **Reproduction:** Reuse another user's key.
- **Evidence:** `working-notes/backend_core_static_review.md (BE-14, BE-17)`
- **Impact:** Cross-user replay edge cases; PHI retention.
- **Recommended fix:** Add user_id to key scope; TTL job.
- **Dependencies:** —
- **Estimated effort:** 6 h
- **Acceptance criteria:** Keys scoped and purged after 24 h.
- **Required regression tests:** Tests.
- **Source refs:** BE-14, BE-17

## AUD-041

### Auth hardening: no aud/iss, no server-side revocation/logout, no per-account lockout

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** Authentication
- **Affected files:** `backend/app/security/jwt.py`; `frontend/app/api/auth/logout`
- **Current behaviour:** JWT HS256 30-min tokens; logout clears cookie only.
- **Expected behaviour:** Revocable sessions, aud/iss, lockout.
- **Root cause:** MVP scope.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-21, FE-17)`
- **Impact:** Stolen tokens valid until expiry.
- **Recommended fix:** Token versioning/denylist; adopt IdP (NFR-006).
- **Dependencies:** AUD-038
- **Estimated effort:** 12 h
- **Acceptance criteria:** Logout invalidates token.
- **Required regression tests:** Auth tests.
- **Source refs:** BE-21, FE-17

## AUD-043

### UX/accessibility gaps: no confirmations on irreversible actions, focus bugs, no loading UI

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** Frontend (NFR-009)
- **Affected files:** `frontend/components/proposals/DecisionDialog.tsx`; `frontend/app/**/page.tsx`
- **Current behaviour:** Finalize/void/abandon without confirmation; dialog focus lands on disabled button; no loading.tsx. Browser check: inputs labelled, no horizontal overflow at 768 px.
- **Expected behaviour:** WCAG 2.1 AA for core flows.
- **Root cause:** Not prioritised.
- **Reproduction:** —
- **Evidence:** `working-notes/frontend_static_review.md (FE-15, FE-16, FE-18)`
- **Impact:** Accidental irreversible actions.
- **Recommended fix:** Confirm dialogs, focus management, axe-core CI.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** axe-core: 0 serious violations.
- **Required regression tests:** a11y tests.
- **Source refs:** FE-15, FE-16, FE-18

## AUD-044

### N+1 and duplicate reads (patient names per row, /users/me twice per navigation, history queries)

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** Performance
- **Affected files:** `frontend/lib/patient-names.ts`; `backend/app/services/patient_history_service.py`
- **Current behaviour:** Per-row fetches and repeated reads.
- **Expected behaviour:** Batched reads.
- **Root cause:** Convenience implementation.
- **Reproduction:** —
- **Evidence:** `working-notes (FE-19, BE-27)`
- **Impact:** Latency grows with list size.
- **Recommended fix:** Batch endpoints/joins; request-scoped cache.
- **Dependencies:** —
- **Estimated effort:** 8 h
- **Acceptance criteria:** Constant query count per page.
- **Required regression tests:** Query-count tests.
- **Source refs:** FE-19, BE-27

## AUD-045

### Record lifecycle inconsistencies: documents editable after encounter closure; PATCH patient full-replace; edit ownership inconsistent

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Domain rules
- **Affected files:** `backend/app/services/clinical_document_service.py`; `backend/app/api/v1/endpoints/patients.py`
- **Current behaviour:** See BE-22/23/26.
- **Expected behaviour:** Consistent lifecycle rules.
- **Root cause:** Per-module evolution.
- **Reproduction:** —
- **Evidence:** `working-notes/backend_core_static_review.md`
- **Impact:** Data quality.
- **Recommended fix:** Lifecycle guards; PATCH semantics.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** Rules tested.
- **Required regression tests:** Service tests.
- **Source refs:** BE-22, BE-23, BE-26

## AUD-046

### Maintainability hot spots: god classes (886/734 lines), 1,349-line assertion lexicon, 17.7k-line evaluation package

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** Code quality
- **Affected files:** `backend/app/services/patient_intake_service.py`; `backend/app/services/workflow_orchestration_service.py`; `backend/app/llm/fact_assertion.py`; `backend/app/evaluation/`
- **Current behaviour:** Large modules with mixed responsibilities; evaluation code larger than the AI runtime.
- **Expected behaviour:** Cohesive modules < 500 lines.
- **Root cause:** Incremental accretion.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-28, AI-24)`
- **Impact:** Change risk.
- **Recommended fix:** Extract use-case services; split lexicon data from code.
- **Dependencies:** AUD-034
- **Estimated effort:** 40 h
- **Acceptance criteria:** No module > 600 lines in services/llm.
- **Required regression tests:** Existing tests.
- **Source refs:** BE-28, AI-24

## AUD-047

### Production startup coupled to test-safety logic (hard-coded protected test port 5543) and needs DDL privileges

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Backend startup
- **Affected files:** `backend/app/db/safety.py`; `backend/app/db/startup.py`; `backend/app/orchestration/runtime.py`
- **Current behaviour:** Runtime code references developer-machine ports; checkpoint setup at startup requires DDL.
- **Expected behaviour:** Startup with least privilege; environment-agnostic code.
- **Root cause:** Local safety rails embedded in app.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-24)`
- **Impact:** Deployment friction.
- **Recommended fix:** Move safety rails to test harness; run checkpoint migrations as a job.
- **Dependencies:** AUD-039
- **Estimated effort:** 8 h
- **Acceptance criteria:** App starts with DML-only role.
- **Required regression tests:** Startup test.
- **Source refs:** BE-24

## AUD-048

### Intake flow inconsistencies (duplicate data entry; doctor-facing intake routes unreachable)

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** BUG · **Component:** Intake
- **Affected files:** `frontend/components/PatientIntakeWorkflow.tsx`; `backend/app/api/v1/endpoints/patient_intake.py`
- **Current behaviour:** Same data asked twice; intake routes admin-only in practice.
- **Expected behaviour:** Single-entry flow.
- **Root cause:** Two intake designs coexist.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-25, FE-14)`
- **Impact:** Staff friction.
- **Recommended fix:** Unify manual and interview intake.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** Each datum asked once.
- **Required regression tests:** E2E test.
- **Source refs:** BE-25, FE-14

## AUD-050

### Optimistic concurrency missing on several mutable aggregates; free-text PHI in append-only audit metadata

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** Data integrity / privacy
- **Affected files:** `backend/app/models/*.py`; `backend/app/services/audit_service.py`
- **Current behaviour:** Lost-update risk on some entities; PHI copied into immutable audit metadata cannot be erased.
- **Expected behaviour:** Version columns; audit stores references not free text.
- **Root cause:** Design omission.
- **Reproduction:** —
- **Evidence:** `working-notes (BE-16, BE-18)`
- **Impact:** Lost updates; retention/erasure conflicts.
- **Recommended fix:** Add version columns; minimise audit payloads.
- **Dependencies:** —
- **Estimated effort:** 12 h
- **Acceptance criteria:** Concurrent PATCH returns 409.
- **Required regression tests:** Tests.
- **Source refs:** BE-16, BE-18

## AUD-051

### AI provenance incomplete and misc AI design issues (proposals lack model id; model chooses document_type; read path may create indexes)

- **Severity:** P3 · **Confidence:** Confirmed by code reading · **Type:** ENHANCEMENT · **Component:** AI governance
- **Affected files:** `backend/app/services/clinical_proposal_generator.py`; `backend/app/rag/runtime.py`
- **Current behaviour:** Live proposal proposer.llm_model=null; see AI-13, AI-19, AI-20, AI-21, AI-22.
- **Expected behaviour:** Full provenance on every AI artefact.
- **Root cause:** Partial metadata plumbing.
- **Reproduction:** —
- **Evidence:** `evidence/live/probe-b-results.json (B7)`; `working-notes/ai_rag_static_review.md`
- **Impact:** Weak model governance.
- **Recommended fix:** Record provider/model/prompt hash on all outputs.
- **Dependencies:** —
- **Estimated effort:** 10 h
- **Acceptance criteria:** Every AI artefact has model + prompt version.
- **Required regression tests:** Tests.
- **Source refs:** AI-13, AI-19, AI-20, AI-21, AI-22
