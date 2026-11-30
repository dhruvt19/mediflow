# Remediation status - 28 November 2026

Status of all 51 findings in the independent audit (`issue_register.csv`).
Fixed means implemented in this working tree **and** covered by new or updated tests.
Nothing here is committed to a branch; overnight steps are saved as `refs/backups/overnight/*`.
On the night of 27–28 Nov the 22 findings still open and the 4 partial ones were worked through:
23 are now fixed and 3 remain partial, each for a reason that needs the owner or hardware rather
than code: AUD-027 (the p95 target needs GPU or more model workers), AUD-036 (the image risk
ledger waits for the owner's reconfirmation) and AUD-038 (no staging environment or real identity
provider; the owner chose deploy-ready only). Owner decisions taken that night: the patient access
rule (AUD-024), a backup before each demo-database migration, the least-privilege database login,
and the dependency downloads (Playwright, axe-core, openapi-typescript, OpenTelemetry, psycopg 3.3,
newer base images).

| Status | Count |
|---|---|
| Fixed 26 Nov | 11 |
| Fixed 27 Nov | 14 |
| Fixed 27–28 Nov | 23 |
| Partial 27–28 Nov | 3 |

| ID | Priority | Finding | Status | Notes |
|---|---|---|---|---|
| AUD-001 | P0 | Grounding post-processor discards record-supported statements and corrupts clinical text in AI drafts | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-002 | P1 | Retrieved hospital protocols never reach the generated document (no citations in any live draft) | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-003 | P1 | No retrieval relevance threshold: off-topic queries always return evidence_found=true | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-004 | P1 | Provider lease leak: one LLM timeout permanently locks the user out of all AI features and fails /ready | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-005 | P1 | Provider rate limits/transient errors: immediate retries, Retry-After ignored, inconsistent 500 vs 503 | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-006 | P1 | Unauthenticated self-registration creates active doctor accounts; weak passwords accepted | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-007 | P1 | Audit trail gaps: access denials, reads, downloads and AI/retrieval calls are not recorded; no export | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-008 | P1 | Identifiable patient data (full name, DOB, all intake fields) is sent to an external LLM provider | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-009 | P1 | All browser logins share one rate-limit bucket (the Next.js server IP) | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-010 | P1 | Pre-visit summary displays claims its own grounding marked unverifiable; UI calls it 'grounded' | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-011 | P1 | 1,303 DB-backed backend tests are never executed in CI; orphaned security test; one invalid concurrency test | Fixed 26 Nov | See DEMO_RUNBOOK.md section 5. |
| AUD-038 | P1 | Production platform prerequisites absent (deployment target, TLS, SSO/MFA, monitoring, automated backups, DR) | Partial 27–28 Nov | Deploy-ready: Compose production stack (TLS proxy, internal networks, secrets as files, migrate/backup/maintenance services, model tier), monitoring overlay, Terraform for AWS ap-south-1, operations docs; a real backup + restore drill passed (RTO 16.6 s, 30 tables matched). SSO/MFA through an OIDC IdP is implemented and tested (local test keys). **Not met:** no staging environment (owner chose deploy-ready only); no real IdP connected; Terraform unvalidated (no terraform binary). |
| AUD-012 | P2 | Payment can be recorded on a voided invoice (void/payment race) | Fixed 27 Nov | Void locks the invoice row like payments; paid amount read from payment rows. 10-round race test. |
| AUD-013 | P2 | Cross-patient encounter references accepted; nonexistent encounter → 500 | Fixed 27 Nov | Linked visit must exist and belong to the same patient (appointments, proposals, pre-visit summaries): 400, never 500. |
| AUD-014 | P2 | Detail pages render another patient's record under the wrong patient context | Fixed 27 Nov | Invoice, medication and counselling detail pages compare the record's patient_id with the patient being viewed (`lib/record-ownership.ts`) and return 404 on a mismatch. Test: `tests/record-ownership-pages.test.tsx` (mismatch 404s, match renders, all three pages). |
| AUD-015 | P2 | Administrators (non-clinicians) can decide clinical proposals and reject workflows | Fixed 27 Nov | Assigned doctor only for approve/reject/regenerate; doctors only for proposal decisions (admins read, 403 on decide). |
| AUD-016 | P2 | Unvalidated Idempotency-Key / X-Correlation-ID headers: 500s and forgeable audit correlation | Fixed 27 Nov | Idempotency-Key validated (1-128 safe chars, else 422); unsafe X-Correlation-ID replaced by a server UUID (64-char columns). |
| AUD-017 | P2 | No browser security headers, no CSRF/Origin checks on BFF mutations | Fixed 27–28 Nov | Per-request CSP nonce and static security headers; `proxy.ts` refuses cross-site or Origin-less state changes (403 `origin_mismatch`/`origin_missing`). Tests: `security-headers.test.ts`, E2E security spec. |
| AUD-018 | P2 | File uploads trust the client content-type; blob writes not atomic with the DB | Fixed 27 Nov | Magic-byte check per declared type (MZ-as-PDF refused, executables refused); bytes deleted only after the row delete commits; stored bytes removed on rollback. |
| AUD-019 | P2 | No global request-body limit; bodies parsed before authentication | Fixed 27 Nov | Global streaming body limit before routing/auth: 5 MiB, uploads file size + 1 MiB; declared and chunked oversize both 413. |
| AUD-020 | P2 | Prompt data delimiters are not escaped; injected delimiters leak into stored drafts | Fixed 27 Nov | Runs of 3+ angle brackets broken inside every data/instruction block; delimiter tokens stripped from model output; 20-injection suite. |
| AUD-021 | P2 | Knowledge ingestion has no cross-store consistency or version retirement; citations not reproducible | Fixed 27–28 Nov | Re-ingestion builds a new generation in both stores, verifies it, then switches the active generation in one PostgreSQL transaction; a failed build is deleted and the old one keeps serving; retrieval reads only the live generation, and refuses one written by a different embedding model. Citations in saved revisions are pinned by document, version, SHA-256 and generation (passage text is not copied: stored drafts must not hold unsupported text). Tests: `test_knowledge_generations*.py`, `test_rag_model_identity.py`. |
| AUD-022 | P2 | Intake LLM extraction can fill/overwrite other required fields; verbatim fallback unlabeled | Fixed 27–28 Nov | The model fills only the asked field; other mentions are kept as unconfirmed for staff; each value is labelled `model_extracted` or `verbatim_answer` and shown in the review step. |
| AUD-023 | P2 | AI evaluation mostly scores hand-written fixtures; no negative retrieval set; prompts changed without version  | Fixed 27–28 Nov | Prompt-version lock: every production prompt is rendered through the real call path and pinned by SHA-256; an edit without a new version fails CI (all prompts re-versioned, since 6244887 and later fixes had changed them in place). Replay gate (`python -m app.evaluation.replay`): captured live outputs through today's pipeline; it fails on simulated AUD-001 regressions and on an injection leak. 12 negative retrieval queries (proposed, pending clinician review): false-evidence rate 0.0 on the live demo indexes. Not done: clinician-reviewed set; fresh live captures (needs provider spend). |
| AUD-024 | P2 | Divergent patient-authorization rules; patient history exposes other doctors' finalized notes | Fixed 27–28 Nov | One policy for every patient read (owner decision): assigned visit or non-cancelled appointment; history shows all doctors' finalized notes but only the doctor's own drafts. Matrix test `test_patient_access_policy.py`. |
| AUD-025 | P2 | Configuration fails open when APP_ENV is unset | Fixed 27 Nov | Unset APP_ENV with the default JWT secret refuses to start; llm_api_key hidden from repr; CORS origins validated (fixed JSON-list mis-parse). |
| AUD-026 | P2 | LLM calls run inside open DB transactions holding advisory locks; checkpoint/domain writes not atomic | Fixed 27–28 Nov | Model calls run before the idempotent transaction opens (start, regenerate); GET is read-only and reports `needs_reconciliation`, repaired by `POST /workflows/{id}/reconcile`, which the UI calls automatically. |
| AUD-027 | P2 | RAG retrieval is CPU-bound in-process: ~0.8 req/s, p95 12.6 s at 10 concurrent | Partial 27–28 Nov | Local search went from about 12 s to 1.8 s (`localhost` cost about 2 s per new connection on Windows; defaults are now `127.0.0.1`). A bulkhead (4 model calls at a time, retryable 503 when busy) keeps throughput at about 0.75 req/s instead of collapsing to 0.54; query-embedding cache; a separate token-protected model-serving tier (`python -m app.model_server`) with Compose wiring; benchmark tool. Micro-batching was measured slower on CPU and not kept. **Not met:** p95 ≤ 2 s at 50 concurrent needs about 30× this host's throughput (GPU or more workers). See `docs/operations/RAG_PERFORMANCE.md`. |
| AUD-028 | P2 | Observability: logs drop message text and stack traces; provider failures lack status; metrics per-process and | Fixed 27–28 Nov | Protected `/api/v1/metrics/prometheus` (scraper token or admin) with latency histograms and status counts by route template; OpenTelemetry traces over OTLP (W3C `traceparent` honoured); logs carry trace ids and PHI-free stack frames (no messages); FastAPI's native telemetry (raw URLs, queries, exception text) switched off; exact p95/5xx alerts and a Grafana dashboard. Tests: `test_metrics_access.py`, `test_observability_export.py`. |
| AUD-029 | P2 | Conflicting follow-up slot is rejected but no alternative slot is proposed | Fixed 27 Nov | Overlap failure returns up to 3 next free slots (alternative_slots + readable message). |
| AUD-030 | P2 | Frontend shows backend failures as empty states and loses error details | Fixed 27 Nov | Dashboard panels show "Couldn't load …" with Try again (`components/ui/LoadError.tsx`) instead of an empty state; a failed next-question request shows a retryable error, never "no further questions"; the Pre-Visit Copilot keeps the backend's error message (it was lost to a stale closure) and no longer claims "Nothing was saved". Tests: `dashboard-load-errors`, `progressive-question`, `pre-visit-copilot`. |
| AUD-031 | P2 | Frontend types hand-written; tests mock fetch; no contract or browser E2E tests | Fixed 27–28 Nov | OpenAPI-generated types with a CI drift check over 85+ types and every route the UI calls; 16 Playwright journeys, an axe-core scan (3 tests) and a CSP-guard self-test on a throwaway stack, gated in CI. The two vocabulary gaps it found (`PatientPublic.sex`, intake `field_provenance`) were fixed. |
| AUD-032 | P2 | Time-zone handling: counselling default time in UTC in a local input; server-rendered times unlabelled | Fixed 27 Nov | Counselling session time and the date-of-birth limit use the local clock (`localDateTimeInputValue` / `localDateInputValue` in `lib/format.ts`), not UTC; `formatDateTime` labels the time zone. Tests in `format.test.ts` and `counselling-session-form.test.tsx` run in Asia/Kolkata. |
| AUD-033 | P2 | Patient/doctor pickers silently capped at 100 with no search | Fixed 27–28 Nov | Server-side, debounced search pickers for patients and doctors (escaped LIKE), with the preselected patient always present. |
| AUD-034 | P2 | Type checking covers 4 files; whole backend has 316 mypy errors in 85 files | Fixed 27–28 Nov | `mypy --strict` over all of `app` (341+ files): 364 errors → 0, enforced by CI (`files = ["app"]`); 8 targeted ignores, each with a code and reason. One real bug found and fixed (`claimed_fact_is_grounded` always raised). |
| AUD-036 | P2 | Container images carry 108 HIGH advisories under a time-boxed engineering risk acceptance | Partial 27–28 Nov | Images: 52 HIGH, 0 CRITICAL (was 114 HIGH), none with an upstream fix, each analysed as not reachable; psycopg 3.3.9 upgrade moves its bundled OpenSSL 3.5.4 → 3.5.9 (invisible to Trivy). **Waiting on the owner:** the risk ledger fails closed until the owner reconfirms `reports/ci/aud036/proposed-exceptions-aud036.json`. |
| AUD-039 | P2 | Database hardening gaps: TRUNCATE bypasses append-only audit; app connects as owner; 27 unindexed FKs | Fixed 27–28 Nov | TRUNCATE refused on the append-only tables; 27 FK indexes; least-privilege `mediflow_app` login (no DDL/TRUNCATE) on the demo DB; schema tools refuse a migration URL for another database. |
| AUD-042 | P2 | Proposal rationale not safety-checked; safety/unknown-kind failures surface as HTTP 500; silent evidence trunc | Fixed 27 Nov | Unsafe/oversized proposal output is a typed 502 (no 500); directive rationales drop that proposal; evidence truncation keeps whole lines with an explicit note. |
| AUD-049 | P2 | Proposal-generation contract not implemented (encounter_limit ignored, encounter_id not scoping evidence) | Fixed 27 Nov | encounter_limit honoured; encounter_id scopes proposal evidence to that visit. |
| AUD-035 | P3 | Documentation sprawl and drift (≈108k lines of reports/docs vs ≈63k lines of application code) | Fixed 27–28 Nov | README rewritten for the current system; the phase narrative kept verbatim in `docs/history/README-phase-history.md`; historical reports classified in `docs/history/INDEX.md`. 28 Nov, owner-approved: the 37 historical root reports moved byte-for-byte to `docs/history/reports/` (root now holds only current and Stage 0 contract documents); every move is recorded in `docs/stage-0/baseline-relocations.json`, and `scripts/verify_baseline_relocations.py` (10 tests, run in CI) proves each file still matches its Stage 0 hash. The hash-pinned S0-RC-4 contract was not edited. |
| AUD-037 | P3 | Scope drift and dead paths: billing shipped though out of scope; MCP gateway unused; graph workflow_action nod | Fixed 27–28 Nov | Scope recorded in ADR-0001; the graph's mock action node replaced by `ApprovalCompletionService`; MCP gateway built only when enabled. |
| AUD-040 | P3 | Idempotency keys not scoped to caller and retained forever with PHI responses; GET endpoints write | Fixed 27–28 Nov | Idempotency keys scoped to the caller (NULLS NOT DISTINCT), 24 h retention with a purge job; replay checks authorization before reading. |
| AUD-041 | P3 | Auth hardening: no aud/iss, no server-side revocation/logout, no per-account lockout | Fixed 27–28 Nov | Tokens carry iss/aud/jti/ver; server-side revocation on logout and logout-all; per-account lockout (5 failures, 15 min). |
| AUD-043 | P3 | UX/accessibility gaps: no confirmations on irreversible actions, focus bugs, no loading UI | Fixed 27–28 Nov | Confirmations and focus fixes (27 Nov) plus an axe-core WCAG 2.1 AA scan of the sign-in page and 12 core pages in CI; it found colour contrast below 4.5:1 on every page, fixed (muted text darkened); now 0 violations of any severity. |
| AUD-044 | P3 | N+1 and duplicate reads (patient names per row, /users/me twice per navigation, history queries) | Fixed 27–28 Nov | Batched patient names, request-cached `/users/me`, batched history queries; query-count tests. |
| AUD-045 | P3 | Record lifecycle inconsistencies: documents editable after encounter closure; PATCH patient full-replace; edit | Fixed 27–28 Nov | Drafts locked after the visit closes (27 Nov); PATCH patient is a true partial update; record edit-ownership rules (`record_ownership.py`). |
| AUD-046 | P3 | Maintainability hot spots: god classes (886/734 lines), 1,349-line assertion lexicon, 17.7k-line evaluation pa | Fixed 27–28 Nov | No module over 600 lines in `services`/`llm` (e.g. `fact_assertion.py` 1,349 → 102, orchestration 1,243 → 587, intake 1,169 → 550), split into cohesive modules with stable import paths. |
| AUD-047 | P3 | Production startup coupled to test-safety logic (hard-coded protected test port 5543) and needs DDL privileges | Fixed 27–28 Nov | Checkpoint tables are a deploy step, not startup; startup verifies schema head and least privilege; protected ports come from configuration. |
| AUD-048 | P3 | Intake flow inconsistencies (duplicate data entry; doctor-facing intake routes unreachable) | Fixed 27–28 Nov | One intake entry path with prefill (Edit intake); staff intake routes admin-only. |
| AUD-050 | P3 | Optimistic concurrency missing on several mutable aggregates; free-text PHI in append-only audit metadata | Fixed 27–28 Nov | Version columns with expected-version 409s on editable aggregates; review decisions as rows; audit metadata restricted to an allowlist (strict in tests). |
| AUD-051 | P3 | AI provenance incomplete and misc AI design issues (proposals lack model id; model chooses document_type; read | Fixed 27–28 Nov | Every AI artefact stores provider, model, prompt version and prompt-template SHA-256 (revisions, pre-visit summaries, proposals, extracted intake values); the model cannot choose the document type in production; question wording has its own prompt; read paths never create indexes; model revisions pinned; merged chunks keep all section labels. Migration `a1f4c7e9d2b6`. |

## Verification (28 Nov, after the last change)

| Check | Result |
|---|---|
| Offline backend suite (`run_offline_tests.py`) | 2,038 passed (1 long-standing manifest deselect) + 14 isolation guards; also passed on psycopg 3.3.9 |
| Database suite (newly owned PostgreSQL, `--suite database`) | 1,443 passed, 6 skipped, **0 deselected** |
| Security acceptance (throwaway services) | 204 passed |
| Connected acceptance (throwaway RAG stack, real models) | 28 passed + 5 plumbing |
| Lifecycle acceptance | 23 passed |
| Transport acceptance (real HTTP server) | 1 passed |
| Frontend | contract check, type-check and lint pass; 355 unit tests pass; 20 Playwright tests (core journeys, AUD-017 browser security, axe-core WCAG 2.1 AA scan, CSP guard) pass against a production build on a throwaway stack |
| ruff, ruff format, mypy `--strict` (357 files, 0 errors), pylint baseline (63, none new), scripts unit tests (36) | all pass |
| Demo database (5545) | Backed up first (`secrets/backups/5545-mediflow_recovery-pre-a1f4-b8d3-20261128-025408.dump`, 301 entries), then migrated to `b8d3e6f1a7c4` with owner approval; `mediflow_app` grants intact (no TRUNCATE); data unchanged (5 patients, 5 users, 406 audit events, 5 revisions). |
| Demo boot on 5545 with the real `backend/.env` | `/health` 200, `/ready` 200, knowledge health ok (backend details hidden from anonymous callers), `/metrics` 401 without credentials. |
| Backend image with psycopg 3.3.9 | Trivy 50 HIGH / 0 CRITICAL (unchanged; with the frontend image's 2, 52 in total); bundled OpenSSL 3.5.9 and libpq 18; image verifier PASS. |

Fixed during this verification (tests only; the product behaviour was already correct):

- Two security-suite tests predated the night's hardening: one forged a token without the new
  `iss`/`aud`/`jti`/`ver` claims (so it was rejected before the role check it meant to test), and
  one edited an intake record without the `version` that AUD-050 now requires. Both now build the
  request the API expects and still test the same attack.
- The traffic replay race test, deselected since 26 Nov, ran its two "concurrent" requests on one
  shared connection, so they could never race on PostgreSQL's unique reservation (and failed about
  one run in three). It now uses two real connections, a committed user and the `committed_state`
  cleanup; 6 of 6 runs pass and the database suite deselects nothing.
- The acceptance harness's record tracker assumed every table has an `id` column
  (`revoked_access_tokens` is keyed by `jti`); the expected Alembic head is now read from the
  migration files instead of a constant.

Not run: the MF-04 fault suite (it writes over retained 2 Nov evidence). No test touched the
protected 5543/5544 databases; 5545 was changed only by the approved, backed-up migration. No
live AI provider call was made: the acceptance harnesses run with an empty provider key behind an
offline network guard. The acceptance harness fetches its two revision-locked public models
(BGE-small, MiniLM cross-encoder) anonymously from Hugging Face into a private temporary folder
and verifies every file against its SHA lock (`phase12_e2e/model-lock.json`).
