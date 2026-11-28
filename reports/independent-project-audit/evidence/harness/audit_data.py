"""Single source of truth for the structured audit outputs (issues, features, scores, roadmap)."""

# Confidence: RC = runtime-confirmed in this audit; CC = confirmed by reading code; S = suspected.
# Type: BUG, DESIGN-GAP, MISSING, TEST-GAP, ENHANCEMENT
I = []


def issue(id, sev, conf, typ, title, comp, files, current, expected, root, repro, evidence, impact, fix,
          deps, hours, accept, tests, refs):
    I.append(dict(id=id, severity=sev, confidence=conf, type=typ, title=title, component=comp, files=files,
                  current_behavior=current, expected_behavior=expected, root_cause=root, reproduction=repro,
                  evidence=evidence, impact=impact, recommended_fix=fix, dependencies=deps,
                  effort_hours=hours, acceptance_criteria=accept, regression_tests=tests, source_refs=refs))


EV = "evidence/"
issue("AUD-001", "P0", "RC", "BUG",
      "Grounding post-processor discards record-supported statements and corrupts clinical text in AI drafts",
      "AI documentation (FR-004)", ["backend/app/llm/grounding.py:99-125 (split_claims)", "backend/app/llm/fact_assertion.py:423-460", "backend/app/services/documentation_agent.py:72-90"],
      "Raw model output for a C. difficile encounter correctly listed setting, penicillin allergy, clindamycin and the chief complaint with valid claimed_facts; the stored draft became 'Hospital inpatient, shared room. difficile infection.'. In 2 of 2 normal workflow runs the Subjective section was replaced by 'Insufficient evidence…' although the intake record contained the complaint. 4/4 live drafts were flagged document_insufficient.",
      "Record-supported statements survive grounding verbatim; unsupported claims are withheld without altering the meaning of neighbouring text.",
      "split_claims ends a claim at every '.', '!' or '?' except digit.digit, so abbreviations (C. difficile, Dr., e.g., q.d.) split claims mid-phrase; each fragment is validated independently, so supported fragments fail and meaningless fragments pass.",
      "Start a workflow for an encounter whose intake chief_complaint contains 'C. difficile'; compare provider raw content (diag-provider-cdiff.json) with documentation_draft.sections.",
      [EV + "live/diag-provider-cdiff.json", EV + "live/diag-provider-inject.json", EV + "live/probe-b-results.json (B1, B2)", "browser: encounter page shows corrupted subjective"],
      "Core value proposition (AI-drafted documentation) delivers empty or semantically corrupted content; clinicians must rewrite everything; corrupted text could be finalized.",
      "Replace the hand-rolled splitter with an abbreviation-aware sentence segmenter (or claim-level spans returned by the model as structured items); validate claims against claimed_facts/source ids rather than re-parsing prose; never emit a partial sentence — withhold the whole sentence. Add a golden regression set of real draft outputs.",
      "AUD-023 (model-in-loop evaluation)", 32,
      "On a 30-case synthetic set, ≥95% of record-supported facts present in raw output survive grounding; 0 cases produce truncated tokens; C. difficile / Dr. / e.g. cases pass.",
      "Unit tests for split_claims with abbreviations; replay tests using captured raw provider outputs; end-to-end workflow test asserting chief complaint survives.",
      ["Auditor runtime", "AI-18"])
issue("AUD-002", "P1", "RC", "DESIGN-GAP",
      "Retrieved hospital protocols never reach the generated document (no citations in any live draft)",
      "AI documentation / RAG (FR-003, FR-004)", ["backend/app/llm/prompts.py (documentation prompt)", "backend/app/llm/grounding.py", "backend/app/services/documentation_agent.py:93-143"],
      "The correct SOP is retrieved at rank 1, but every live draft has citation_ids=[] in all sections; Assessment and Plan are forced to 'clinician_required'. Retrieved knowledge has no observable influence on the stored document.",
      "FR-004: 'output includes visible source citations for every clinical claim'; FR-003 passages flow into the draft with citations.",
      "Prompt/schema design forbids model content in Assessment/Plan (correct for diagnosis/treatment safety) but provides no protocol-guidance section, so there is no place where knowledge passages can be cited.",
      "Run any workflow; inspect documentation_draft.sections[*].citation_ids.",
      [EV + "live/probe-b-results.json", EV + "live/diag-provider-cdiff.json"],
      "The RAG subsystem (largest AI investment) does not contribute to the user-visible output; FR-003/FR-004 acceptance cannot pass.",
      "Add an explicit 'Relevant hospital protocol' section (non-diagnostic, quotes/cites SOP steps), require citation_ids from the retrieved set, validate them in CitationGroundingValidator, and render them in the UI.",
      "AUD-001, AUD-003", 40,
      "For encounters with an on-topic SOP, ≥90% of drafts contain ≥1 valid citation to a retrieved chunk; 0 citations to non-retrieved chunk ids.",
      "Citation validation unit tests; live/replay evaluation cases with expected citations.",
      ["Auditor runtime", "AI-06"])
issue("AUD-003", "P1", "RC", "BUG",
      "No retrieval relevance threshold: off-topic queries always return evidence_found=true",
      "RAG retrieval (FR-003)", ["backend/app/rag/hybrid.py:105,121"],
      "'chemotherapy leukemia pacemaker MRI' returns 3–5 passages with evidence_found=true and cross-encoder scores ≈ -11.2 (relevant hits score +6.9). Ankle-sprain encounter retrieved hypoglycemia/fall-prevention protocols as evidence.",
      "FR-003: 'Given a query with no matching protocol … the system explicitly states no guideline was found'.",
      "evidence_found = bool(passages); no score floor on rerank or fusion scores.",
      "POST /api/v1/knowledge/retrieve {query:'chemotherapy leukemia pacemaker MRI'} and inspect retrieval_metadata.evidence_found and rerank_score.",
      [EV + "live/probe-a-results.json (A4.rag_negative)", EV + "live/durability.json (b2_knowledge)"],
      "Irrelevant protocols are presented as source evidence; the no-guideline path is unreachable.",
      "Apply a calibrated rerank-score threshold (e.g. > 0 for ms-marco MiniLM, tuned on a labelled set with negatives); set evidence_found from post-threshold results; surface 'No relevant guideline found'.",
      "AUD-023 (negative evaluation set)", 16,
      "On ≥20 negative queries, ≥95% return evidence_found=false; golden Recall@3 stays ≥0.95.",
      "Negative retrieval tests; threshold calibration test.",
      ["AI-03"])
issue("AUD-004", "P1", "RC", "BUG",
      "Provider lease leak: one LLM timeout permanently locks the user out of all AI features and fails /ready",
      "LLM usage controls", ["backend/app/core/traffic.py:200-231,286-304", "backend/app/llm/client.py:139-153", "backend/app/api/v1/endpoints/health.py:16-31"],
      "A timeout/connection error marks the lease uncertain forever; reserve_provider counts all leases. In the audit store one timeout produced 429 on the same request's retry, 429 for that doctor on a healthy instance 75 s later ('Try again in 60 seconds' is false), and /ready=503. The developer store already holds 3 uncertain leases since 2026-11-04/18 (3 of 4 global slots).",
      "Stale/uncertain leases expire or are reconciled automatically; readiness reflects service health, not historic accounting.",
      "No expiry for uncertain leases; readiness fails on any uncertain/expired lease; connect errors (nothing sent) are also treated as uncertain.",
      "Run backend with LLM_TIMEOUT_SECONDS=0.05, start a workflow, then call /ready and start another workflow as the same user.",
      [EV + "live/lease-lockout-demo.json", EV + "COMMAND_LOG.md (#15)"],
      "Self-inflicted denial of service of all AI features; container healthcheck marks the API unhealthy indefinitely.",
      "Expire uncertain leases after lease_seconds (still charging the credit), treat ConnectError as terminal, exclude expired leases from concurrency counts, and make /ready report degraded AI capacity instead of failing.",
      "", 12,
      "After a forced timeout the user regains AI access ≤ lease_seconds; /ready stays 200 with an 'ai_capacity' field.",
      "Traffic-control unit tests with fake clock; integration test with forced timeout.",
      ["BE-03", "AI-01"])
issue("AUD-005", "P1", "RC", "BUG",
      "Provider rate limits/transient errors: immediate retries, Retry-After ignored, inconsistent 500 vs 503",
      "LLM client / workflow API", ["backend/app/llm/structured.py:111-129", "backend/app/services/workflow_orchestration_service.py (start error mapping)"],
      "6 of 31 live provider attempts failed (provider 429); three retries were spent within ~2 s; workflow start returned a generic 500 'workflow_execution_failed' while resume returned 503 'llm_rate_limited' for the same cause; regeneration failed.",
      "Exponential backoff with jitter honouring Retry-After; typed 503/429 to clients; workflow remains resumable.",
      "Backoff only for HTTP 503; typed LLM errors collapsed into WorkflowExecutionError on start.",
      "Issue 3 workflow starts in quick succession on a rate-limited provider account.",
      [EV + "live/backend-live-llm.log (llm.provider events)", EV + "live/probe-a-results.json (A3)", EV + "live/probe-b-results.json (B2.reject_regenerate, B3)"],
      "Demo/production reliability of the core AI path is poor under ordinary provider limits.",
      "Implement backoff (respect Retry-After, cap total wait), map LlmRateLimitError/LlmNotConfigured to 503 with Retry-After everywhere, and add a circuit breaker.",
      "AUD-004", 12,
      "With a provider returning 429 twice then 200, the workflow succeeds; with persistent 429 the client gets 503 + Retry-After.",
      "Mock-transport tests for 429/503/timeout sequences on start and resume.",
      ["AI-07", "AI-17", "AI-10"])
issue("AUD-006", "P1", "RC", "BUG",
      "Unauthenticated self-registration creates active doctor accounts; weak passwords accepted",
      "Authentication", ["backend/app/api/v1/endpoints/auth.py:17-25", "backend/app/services/auth_service.py:35-39", "backend/app/security/password.py:27", "backend/app/core/traffic_middleware.py:87"],
      "POST /auth/register without a token returned 201 for new doctors; password 'password' accepted (min length 8 only); registration is in the 300/min bucket, not the login bucket.",
      "Clinician accounts are provisioned or approved by an administrator/IdP; strong password policy; registration throttled.",
      "Phase-1 open registration was never closed; policy enforces length only.",
      "curl -X POST /api/v1/auth/register -d '{email,password:\"password\",role:\"doctor\"}'",
      [EV + "live/probe-a-results.json (A1)"],
      "Anyone reaching the API can create clinician identities that appear in admin doctor pickers; CPU drain via bcrypt.",
      "Remove public registration (admin-only invite or IdP/SSO per NFR-006); add breached/common-password check; throttle with login bucket.",
      "", 8, "Unauthenticated register returns 401/404; admin invite flow tested; 'password' rejected.",
      "API tests for register authZ and password policy.", ["BE-01", "BE-21"])
issue("AUD-007", "P1", "RC", "BUG",
      "Audit trail gaps: access denials, reads, downloads and AI/retrieval calls are not recorded; no export",
      "Audit (FR-002, FR-008)", ["backend/app/services/pre_visit_summary_service.py:262-276", "backend/app/services/patient_intake_service.py:644-671", "backend/app/api/v1/endpoints/patient_files.py:146-169", "backend/app/services/patient_access.py", "backend/app/api/v1/endpoints/audit_events.py:26-50"],
      "Doctor 2 probing doctor 1's patient/encounter produced no *.access_denied events; reading a pre-visit summary and downloading a file wrote no access event (only patient_file.uploaded); LLM/retrieval executions are not audited individually; audit API has filters but no export.",
      "FR-002: denial recorded; FR-008: every retrieval, generated output, tool call; admin can query/filter/export.",
      "Read-path audit rows are added to sessions that are never committed; denial enums exist but the 404 path does not write them; no export endpoint.",
      "As doctor B GET /patients/{A's patient}; then GET /audit-events as admin.",
      [EV + "live/probe-a-results.json (A2.denial_audit_events = [])", EV + "live/probe-files.json (file_audit_actions)", EV + "live/probe-b-results.json (B6.read_audit = [])"],
      "Must-have FR-008 not met; access monitoring for PHI impossible.",
      "Commit read audits in their own transaction; write denial events before returning 404; add AI execution events (agent, prompt version, model, latency, outcome); add CSV/JSON export with filters.",
      "", 24, "Each listed action yields exactly one audit row; export returns filtered CSV.",
      "Integration tests per event type (with real commit boundaries, not shared-session fixture).", ["BE-02", "FR-008"])
issue("AUD-008", "P1", "CC", "DESIGN-GAP",
      "Identifiable patient data (full name, DOB, all intake fields) is sent to an external LLM provider",
      "Privacy / AI", ["backend/app/services/documentation_agent.py:102-143", "backend/app/services/knowledge_retrieval_agent.py:116-131"],
      "Documentation prompts (~4k tokens observed live) contain name, DOB and full intake; the retrieval-query prompt includes DOB.",
      "Data minimisation: only fields needed for generation; pseudonymised identifiers; provider with BAA/DPA for any PHI.",
      "Prompt builders serialise whole records.",
      "Inspect prompt payload in documentation_agent._authorized_data_blocks.",
      ["working-notes/ai_rag_static_review.md (AI-04)", EV + "live/diag-provider-*.json (prompt_tokens)"],
      "Regulatory/privacy blocker for any real-patient use.",
      "Strip direct identifiers, age-band DOB, add an allow-list of prompt fields, and log a per-call data-category manifest.",
      "", 16, "Prompt snapshot tests show no name/DOB/phone/email.", "Prompt-content tests.", ["AI-04"])
issue("AUD-009", "P1", "CC", "BUG",
      "All browser logins share one rate-limit bucket (the Next.js server IP)",
      "Frontend BFF / auth", ["frontend/app/api/auth/login/route.ts:31-37", "backend/app/core/traffic_middleware.py:86-93", "backend/app/core/config.py:178-179"],
      "The BFF does not forward the client IP and the backend trusts no proxy, so 10 failed logins/min from anyone lock out every user (backend 10/min throttle verified live: attempts 11-12 → 429).",
      "Per-client throttling behind a trusted proxy.",
      "Missing X-Forwarded-For forwarding + TRAFFIC_TRUSTED_PROXIES configuration.",
      "Send 11 bad logins through /api/auth/login, then log in as a different user.",
      [EV + "live/probe-a-results.json (A12)", "working-notes/frontend_static_review.md (FE-01)"],
      "Trivial denial of service of authentication in any deployment.",
      "Forward client IP from the BFF, configure trusted proxy CIDRs, add per-account lockout with backoff.",
      "", 6, "Bad logins from client A do not block client B.", "BFF + backend integration test with two client IPs.", ["FE-01"])
issue("AUD-010", "P1", "RC", "BUG",
      "Pre-visit summary displays claims its own grounding marked unverifiable; UI calls it 'grounded'",
      "AI pre-visit summary", ["backend/app/services/pre_visit_summary_service.py:185-201", "frontend/components/pre-visit/SummaryNarrative.tsx:39-44"],
      "Narrative/sections show medication and allergy while the same payload lists both as dropped_claims verdict 'unverifiable', and gaps say current_medications/known_allergies 'not_asked'; chief complaint absent.",
      "Narrative contains only grounded claims; gaps consistent with displayed facts.",
      "Section text, provenance and citations from the model are stored unvalidated; only claimed facts are checked.",
      "POST /api/v1/pre-visit-summaries for a patient with an intake record.",
      [EV + "live/probe-b-results.json (B6.pre_visit_summary)"],
      "Misleading AI output presented as grounded.", "Build narrative from verified claims only; reconcile gaps with displayed facts; change UI wording.",
      "AUD-001", 16, "No displayed fact appears in dropped_claims; consistency test passes.", "Service tests on captured outputs.", ["AI-02"])
issue("AUD-011", "P1", "RC", "TEST-GAP",
      "1,303 DB-backed backend tests are never executed in CI; orphaned security test; one invalid concurrency test",
      "Testing / CI", ["backend/offline-tests.json", ".github/workflows/ci.yml", "backend/phase12_e2e/ephemeral_environment.py:267-284", "backend/tests/test_traffic_integration.py:48-135", "backend/tests/security_adversarial/test_instruction_workflow.py"],
      "Only 49 of 145 tests/ files are in the offline manifest; acceptance suites add ~6 more. The other 96 files (auth, RBAC, patients, encounters, billing, intake, idempotency, audit…) ran in this audit: 1,295 pass, 2 fail, 6 skip. test_traffic_integration's 'concurrent' race binds both sessions to one shared connection and fails deterministically (test defect; product replays correctly over real connections). test_instruction_workflow needs phase12 fixtures + RAG and passes only when run that way.",
      "Every test in the repository runs in a mandatory CI job with real dependencies.",
      "Stage-2 hardening replaced the legacy fixture lifecycle with a receipt guard but never added the legacy files to an ephemeral suite.",
      "python <harness> (scratchpad legacy_db_tests.py) — see 11_TESTING_AND_COVERAGE_REPORT.md",
      [EV + "legacy-db/legacy-db.xml", EV + "legacy-db-reruns/traffic-reruns.log", EV + "acceptance/*"],
      "Regressions in core CRUD/auth/RBAC paths can merge undetected (e.g. the uncommitted intake change's tests were not in CI).",
      "Add a 'legacy-db' suite to ephemeral_environment and CI; fix the shared-connection test to use an engine-bound factory; move the instruction test into the connected suite; fail CI if any test file is unselected.",
      "", 12, "CI executes ≥2,900 backend tests with 0 unselected files.", "Meta-test that every test file belongs to a suite.", ["Auditor runtime"])
issue("AUD-012", "P2", "RC", "BUG", "Payment can be recorded on a voided invoice (void/payment race)", "Billing",
      ["backend/app/services/billing_service.py:179-203"],
      "1 of 8 concurrent void+payment races ended with status=void and amount_paid=1000; DB shows 1 payment on a void invoice; UI renders 'void' with balance due $40.", "Void and payment serialize on the invoice row; payments rejected on void invoices.",
      "void_invoice takes no row lock (record_payment does).", "Concurrently POST /invoices/{id}/void and /payments.",
      [EV + "live/probe-a-results.json (A8.void_vs_payment_race)", "browser screenshot of INV-000009"], "Financial data integrity (billing is out of PRGD scope but shipped).",
      "SELECT … FOR UPDATE in void_invoice; DB CHECK/trigger preventing payments on void invoices.", "", 4,
      "1,000 concurrent race iterations produce 0 payments on void invoices.", "Concurrency integration test.", ["BE-06"])
issue("AUD-013", "P2", "RC", "BUG", "Cross-patient encounter references accepted; nonexistent encounter → 500", "Appointments / proposals / summaries",
      ["backend/app/services/appointment_service.py:120", "backend/app/services/clinical_proposal_service.py", "backend/app/services/pre_visit_summary_service.py"],
      "Appointment for patient 1 linked to patient 2's encounter returned 201; a random encounter_id returned 500 database_constraint_violation.", "422/404 when encounter does not belong to patient.",
      "encounter_id not validated against patient_id.", "POST /appointments with foreign encounter_id.", [EV + "live/probe-a-results.json (A7)"],
      "Corrupted clinical linkage; 5xx noise.", "Validate encounter ownership in services; map FK violations to 404/422.", "", 6, "Foreign/nonexistent encounter rejected with 4xx.", "API tests.", ["BE-05"])
issue("AUD-014", "P2", "RC", "BUG", "Detail pages render another patient's record under the wrong patient context", "Frontend",
      ["frontend/app/dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx", "…/medications/[recordId]/page.tsx", "…/counselling/[sessionId]/page.tsx"],
      "Patient 1's invoice rendered under /dashboard/patients/{patient2}/billing/{invoice} with patient 2's tabs.", "404 when record.patient_id ≠ URL patientId.",
      "Pages fetch by record id without comparing ownership.", "Navigate to a mismatched URL as admin.", ["browser evidence (audit run)", "working-notes/frontend_static_review.md (FE-02)"],
      "Wrong-patient display risk; actions (record payment) taken in wrong context.", "Compare ids server-side and notFound().", "", 3, "Mismatched URLs return 404.", "Page tests.", ["FE-02"])
issue("AUD-015", "P2", "RC", "BUG", "Administrators (non-clinicians) can decide clinical proposals and reject workflows", "Authorization (FR-007)",
      ["backend/app/services/clinical_proposal_decision_service.py", "backend/app/services/workflow_orchestration_service.py (resume reject)"],
      "Admin decision on a clinical proposal returned 200 (unassigned doctor correctly 404).", "Only the assigned doctor may make clinical decisions (FR-007: deny admin clinical approval).",
      "Decision services check access scope, not clinical role.", "Admin POST /clinical-proposals/{id}/decision.", [EV + "live/probe-b-results.json (B7.admin_decides_proposal)"],
      "Clinical accountability violated.", "Require doctor role + assignment for clinical decisions.", "", 4, "Admin gets 403.", "RBAC tests.", ["BE-11", "AI-23"])
issue("AUD-016", "P2", "RC", "BUG", "Unvalidated Idempotency-Key / X-Correlation-ID headers: 500s and forgeable audit correlation", "API / audit",
      ["backend/app/dependencies/ (get_idempotency_key)", "backend/app/core/middleware.py"],
      "400-char Idempotency-Key → 500 internal_server_error; client-supplied X-Correlation-ID echoed and stored.", "422 for invalid keys; server-generated correlation ids (client value logged separately).",
      "No length/charset validation before DB insert.", "POST /patients with a 400-char Idempotency-Key.", [EV + "live/probe-a-results.json (A5)"], "5xx noise; audit context can be spoofed.",
      "Validate headers (≤64 chars, [A-Za-z0-9-_]); generate correlation ids server-side.", "", 4, "Oversized headers → 422.", "Header validation tests.", ["BE-09"])
issue("AUD-017", "P2", "RC", "MISSING", "No browser security headers, no CSRF/Origin checks on BFF mutations", "Frontend security",
      ["frontend/next.config.mjs", "frontend/lib/api-proxy.ts:43-55,93-101"],
      "Responses carry only X-Powered-By: Next.js (no CSP, X-Frame-Options, nosniff, Referrer-Policy, HSTS); mutating BFF routes rely solely on SameSite=Lax.", "Strict security headers; Origin/Referer validation or CSRF tokens.",
      "Not configured.", "curl -I http://127.0.0.1:3765/login", ["COMMAND_LOG / live header probe", "working-notes/frontend_static_review.md (FE-03, FE-07, FE-09)"],
      "Clickjacking/XSS impact amplification; CSRF exposure if SameSite assumptions break.", "Add headers() in next.config, CSP with nonces, Origin check middleware for BFF POST/PATCH/DELETE.", "", 8, "Security header scan passes; cross-origin POST rejected.", "Header and CSRF tests.", ["FE-03", "FE-07", "FE-09"])
issue("AUD-018", "P2", "RC", "BUG", "File uploads trust the client content-type; blob writes not atomic with the DB", "Patient files",
      ["backend/app/api/v1/endpoints/patient_files.py:56-110", "backend/app/services/file_storage.py"],
      "A Windows executable (MZ header) declared application/pdf was accepted (201); .exe declared as executable correctly rejected; delete removes bytes before the row commit.", "Magic-byte validation, malware scanning hook, atomic storage semantics.",
      "Allow-list compares declared MIME only.", "Upload b'MZ…' as x.pdf.", [EV + "live/probe-files.json"], "Malicious file storage/distribution risk; orphan PHI files.", "Sniff magic bytes, quarantine/AV scan, write-then-commit with compensating cleanup.", "", 8, "MZ-as-PDF rejected.", "Upload validation tests.", ["BE-07", "FE-11"])
issue("AUD-019", "P2", "S", "BUG", "No global request-body limit; bodies parsed before authentication", "API hardening",
      ["backend/app/core/payload_limits.py", "backend/app/main.py"], "Static analysis of FastAPI 0.162 shows multipart/JSON bodies are read before dependencies run; runtime check of a 27 MB unauthenticated upload returned 401 in 0.19 s (inconclusive).",
      "Reject oversized/unauthenticated bodies before buffering.", "Only clinical routes have payload limits.", "Stream 1 GB unauthenticated multipart.", ["working-notes/backend_core_static_review.md (BE-08)", EV + "live/probe-a-results.json (A9)"], "Potential memory/disk exhaustion.",
      "ASGI body-size limit + reverse-proxy client_max_body_size.", "", 4, "Unauthenticated 100 MB request rejected before buffering.", "Load test.", ["BE-08"])
issue("AUD-020", "P2", "RC", "BUG", "Prompt data delimiters are not escaped; injected delimiters leak into stored drafts", "AI safety",
      ["backend/app/llm/prompts.py:130-131"], "Injection text containing <<<END_DATA>>>/<<<BEGIN_DATA>>> was copied into the model output; the stored draft contains '<<<BEGIN_DATA>>>'. The model did not follow the injected instruction (no HIV/morphine in assessment/plan; n=1).",
      "Untrusted text cannot terminate a data block; delimiter tokens never appear in stored output.", "No escaping/encoding of untrusted content.", "Intake chief_complaint with delimiter + override text.", [EV + "live/diag-provider-inject.json"],
      "Prompt-injection surface; artifacts in clinical documents.", "JSON-encode data blocks or use random per-request delimiters; strip control tokens from output.", "AUD-023", 6, "Adversarial suite of ≥20 injections: 0 delimiter leaks, 0 instruction-following.", "Injection regression set (live/replay).", ["AI-08"])
issue("AUD-021", "P2", "CC", "DESIGN-GAP", "Knowledge ingestion has no cross-store consistency or version retirement; citations not reproducible", "RAG ingestion",
      ["backend/app/rag/ingestion.py:90-106", "backend/app/rag/ids.py:14-20"], "Re-ingest deletes only the same version before embedding; old versions stay retrievable; no rollback on single-store failure; chunk ids not content-addressed; cited text not snapshotted.",
      "Atomic versioned index swap; citations reproducible.", "Ingestion written for a static synthetic corpus.", "Ingest v1, edit doc to v2, ingest, query.", ["working-notes/ai_rag_static_review.md (AI-05, AI-06)"], "Stale/contradictory protocol retrieval.", "Blue/green collections+indices with alias swap; content hashes; snapshot cited passages with document revision.", "", 24, "After v2 ingest no v1 chunk retrievable; failure leaves previous alias intact.", "Ingestion integration tests.", ["AI-05", "AI-06"])
issue("AUD-022", "P2", "CC", "BUG", "Intake LLM extraction can fill/overwrite other required fields; verbatim fallback unlabeled", "AI intake (FR-001)",
      ["backend/app/services/intake_questioning.py:145-185", "backend/app/services/patient_intake_service.py:567"], "Extraction output may set fields other than the asked one, so allergy/medication questions can be skipped; uncommitted-change fallback stores whole answer text unlabeled.",
      "Only the targeted field updated; provenance of fallback values marked.", "No per-field verification.", "Answer an onset question with allergy text.", ["working-notes/ai_rag_static_review.md (AI-09)"], "Missed safety-critical intake data.", "Restrict updates to targeted field unless confirmed; label verbatim values.", "", 8, "Cross-field answers do not mark other fields complete.", "Intake unit tests.", ["AI-09"])
issue("AUD-023", "P2", "CC", "TEST-GAP", "AI evaluation mostly scores hand-written fixtures; no negative retrieval set; prompts changed without version bump", "AI evaluation",
      ["backend/app/evaluation/**", "backend/data/knowledge/golden/dataset.json", "backend/app/llm/prompts.py"], "223 of 233 eval cases score authored candidates; golden retrieval set is 15 positive queries; the last stored live run used a different provider/model; commit 6244887 changed prompts without bumping versions.",
      "Model-in-the-loop evaluation with negatives, regression gates in CI on replayed outputs, clinician-reviewed set.", "Evaluation designed for offline determinism.", "Inspect dataset composition.", ["working-notes/ai_rag_static_review.md (AI-14, AI-15)", EV + "live/rag-golden-eval-k*.txt"], "Quality regressions like AUD-001 go undetected.", "Capture live outputs into a replay corpus; add negative queries; bump prompt versions on any text change (lint rule).", "", 40, "Eval gate fails on AUD-001 regression.", "Replay evaluation in CI.", ["AI-14", "AI-15"])
issue("AUD-024", "P2", "CC", "BUG", "Divergent patient-authorization rules; patient history exposes other doctors' finalized notes", "Authorization",
      ["backend/app/services/patient_service.py:97-110", "backend/app/services/patient_access.py:74-85", "backend/app/services/patient_history_service.py:105"], "get_patient requires an assigned encounter; PatientAccessService also accepts an appointment; history queries any doctor's encounters.",
      "One authorization policy used everywhere.", "Duplicated policy logic.", "Doctor with only an appointment reads history.", ["working-notes/backend_core_static_review.md (BE-04)"], "Inconsistent PHI exposure.", "Centralise policy; decide (ADR-S0-001) and test.", "", 10, "Policy matrix tests.", "RBAC matrix tests.", ["BE-04"])
issue("AUD-025", "P2", "CC", "BUG", "Configuration fails open when APP_ENV is unset", "Configuration",
      ["backend/app/core/config.py:120-135,250-320"], "Default APP_ENV=development accepts the public default JWT secret; CORS origins unvalidated; llm_api_key lacks repr=False.",
      "Fail closed unless explicitly development.", "Development default.", "Start with no APP_ENV.", ["working-notes/backend_core_static_review.md (BE-13)"], "Forgeable JWTs if misdeployed.", "Default to production; require explicit dev flag; repr=False on all secrets.", "", 3, "Unset APP_ENV refuses default secret.", "Config tests.", ["BE-13"])
issue("AUD-026", "P2", "CC", "DESIGN-GAP", "LLM calls run inside open DB transactions holding advisory locks; checkpoint/domain writes not atomic", "Orchestration reliability",
      ["backend/app/services/workflow_orchestration_service.py"], "Generation (≈2–38 s observed) runs while a transaction/advisory lock is held.", "Short transactions; outbox/saga for checkpoint + domain writes.", "Synchronous design.", "Start concurrent workflows.", ["working-notes/backend_core_static_review.md (BE-15)"], "Connection pool exhaustion and lock contention under load.", "Move provider calls outside transactions; idempotent persistence step.", "AUD-027", 24, "No DB transaction spans a provider call.", "Concurrency tests.", ["BE-15"])
issue("AUD-027", "P2", "RC", "DESIGN-GAP", "RAG retrieval is CPU-bound in-process: ~0.8 req/s, p95 12.6 s at 10 concurrent", "Performance (NFR-001/002)",
      ["backend/app/rag/embeddings.py", "backend/app/rag/reranker.py", "backend/app/core/traffic.py (per-request fsync)"], "Sequential retrieval p50 1.4 s/p95 1.8 s; concurrency 5 → p95 7.1 s; concurrency 10 → p95 12.6 s; throughput flat at 0.7–0.9 req/s. Traffic controls halve health throughput (488 → 242 req/s).",
      "NFR-001 p95 ≤ 2 s retrieval under target load; NFR-002 ≥500 concurrent encounters.", "Embedding + cross-encoder run synchronously in the API process.", "perf-pooled.json harness.", [EV + "live/perf-pooled.json"], "Cannot scale beyond a handful of users.", "Separate model-serving worker (batching, GPU/ONNX), async endpoints, cache query embeddings, horizontal workers; move quota store to Redis/Postgres.", "AUD-026", 60, "p95 ≤ 2 s at 50 concurrent retrievals.", "Load tests in CI (k6/Locust).", ["BE-27", "Auditor runtime"])
issue("AUD-028", "P2", "RC", "MISSING", "Observability: logs drop message text and stack traces; provider failures lack status; metrics per-process and public", "Observability (NFR-011/012)",
      ["backend/app/core/logging.py", "backend/app/core/observability.py", "backend/app/api/v1/endpoints/health.py:34-49"], "Live logs show events like {event:'application.log'} with no message; provider failures carry only error_category; /metrics and /knowledge/health are unauthenticated; no dashboards/alerts.",
      "Structured logs with safe message templates, exception traces (PHI-scrubbed), provider status codes; Prometheus/OTel export; alerting.", "Privacy-first formatter discards all text.", "Inspect backend-live-llm.log.", [EV + "live/backend-live-llm.log"], "Production incidents cannot be diagnosed.", "Adopt OpenTelemetry, allow-listed log fields, protected metrics endpoint.", "", 24, "A provider 429 is diagnosable from logs alone.", "Logging tests.", ["BE-19", "BE-20"])
issue("AUD-029", "P2", "RC", "MISSING", "Conflicting follow-up slot is rejected but no alternative slot is proposed", "Workflow actions (FR-006)",
      ["backend/app/services/workflow_action_service.py", "backend/app/workflow_actions/"], "Action status 'failed' error appointment_overlap; no alternative returned.", "FR-006: 'conflicting slot is rejected and an alternative proposed'.", "Not implemented.", "POST /workflows/{id}/actions with a busy slot.", [EV + "live/probe-b-results.json (B5)"], "Must-have acceptance criterion unmet.", "Compute next free slots for the doctor and return them.", "", 8, "Conflict response includes ≥1 valid alternative.", "Action API tests.", ["FR-006"])
issue("AUD-030", "P2", "CC", "BUG", "Frontend shows backend failures as empty states and loses error details", "Frontend UX",
      ["frontend/components/ProgressiveQuestion.tsx:112-142", "frontend/components/pre-visit/PreVisitCopilot.tsx:75-86,149-156", "frontend/app/dashboard/page.tsx"], "5xx/429 render as 'No encounters'/'no further questions'; pre-visit failures say 'Nothing was saved' even when it may have committed.",
      "Distinct error states with retry.", "Error/empty conflated.", "Exhaust quota then load dashboard.", ["working-notes/frontend_static_review.md (FE-04, FE-05, FE-06, FE-13)"], "Clinicians may believe no data exists.", "Explicit error components; correct messages.", "", 10, "Error states covered by tests.", "Component tests.", ["FE-04", "FE-05", "FE-06", "FE-13"])
issue("AUD-031", "P2", "CC", "TEST-GAP", "Frontend types hand-written; tests mock fetch; no contract or browser E2E tests", "Frontend testing",
      ["frontend/lib/types.ts", "frontend/tests/**"], "No OpenAPI-derived types; 13 test files cover transport/idempotency but no pages, route handlers, proxy.ts, CRUD forms or document workflow.", "Generated types + contract tests + Playwright E2E.", "Not set up.", "—", ["working-notes/frontend_static_review.md (FE-21)"], "Contract drift undetected.", "openapi-typescript in CI; Playwright suite for 10 core journeys.", "", 32, "CI fails on contract drift; E2E covers core journeys.", "Contract + E2E tests.", ["FE-21"])
issue("AUD-032", "P2", "CC", "BUG", "Time-zone handling: counselling default time in UTC in a local input; server-rendered times unlabelled", "Frontend",
      ["frontend/components/CounsellingSessionForm.tsx:61-63"], "Default off by +5:30 in IST.", "Local or explicit zone.", "Defaulting with toISOString().", "Open new counselling session in IST.", ["working-notes/frontend_static_review.md (FE-08)"], "Wrong session times.", "Use local formatting; label zones.", "", 3, "Default equals local now.", "Component test with TZ.", ["FE-08"])
issue("AUD-033", "P2", "CC", "BUG", "Patient/doctor pickers silently capped at 100 with no search", "Frontend", ["frontend/components/AppointmentForm.tsx", "frontend/app/dashboard/encounters/new"], "Patient #101 cannot be selected.", "Searchable async picker.", "limit=100 single fetch.", "Create 101 patients.", ["working-notes/frontend_static_review.md (FE-10)"], "Feature breaks at small scale.", "Typeahead search endpoint usage.", "", 6, "Any patient selectable.", "Component test.", ["FE-10"])
issue("AUD-034", "P2", "RC", "TEST-GAP", "Type checking covers 4 files; whole backend has 316 mypy errors in 85 files", "Code quality",
      ["backend/pyproject.toml [tool.mypy]"], "Configured gate passes (4 files); `mypy app` reports 316 errors (108 type-arg, 60 no-untyped-def, 43 arg-type, 25 attr-defined…).", "Strict typing for the whole package.", "Incremental adoption stalled.", "mypy app --ignore-missing-imports", [EV + "backend-mypy-wholeapp.log"], "Latent type bugs (e.g. Result.rowcount attr errors).", "Ratchet: expand files list per module; fix attr-defined/arg-type first.", "", 40, "mypy app clean in CI.", "mypy gate.", ["Auditor runtime"])
issue("AUD-035", "P3", "RC", "ENHANCEMENT", "Documentation sprawl and drift (≈108k lines of reports/docs vs ≈63k lines of application code)", "Documentation",
      ["README.md", "*_REPORT.md (root)", "reports/**", "docs/**"], "60+ root-level status reports from prior phases; README mixes historical phase narratives with current state; percentages and PASS claims refer to specific commits; canonical environment is Linux but dev host is Windows.",
      "One current README, ADRs, runbook; historical reports archived.", "Agent-generated evidence accumulation.", "—", [EV + "../machine-readable/audit_coverage_summary.json"], "Onboarding cost; contradictory claims.", "Archive historical reports under docs/history; single source of status.", "", 16, "README describes current system only.", "Docs link check.", ["Auditor"])
issue("AUD-036", "P2", "CC", "MISSING", "Container images carry 108 HIGH advisories under a time-boxed engineering risk acceptance", "Dependency security",
      ["docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json", "backend/Dockerfile", "frontend/Dockerfile"], "Prior hosted scan: 316 backend + 54 frontend advisory instances, 108 HIGH, 0 CRITICAL, accepted for synthetic engineering only until 2026-12-22. npm audit: 0 (re-verified). pip-audit not re-run in this audit (tool absent).",
      "No unremediated HIGH in production images.", "Base image/OS/Python package lag.", "trivy image mediflow-api:ci", ["reports/stage-2-engineering-gates/STAGE_2_FINAL_VERIFICATION.md §6"], "Production security blocker; acceptance expires.", "Rebuild on current bases, upgrade torch/transformers stack, re-scan, shrink image.", "", 24, "0 HIGH/CRITICAL in release images.", "Trivy gate without risk ledger for production profile.", ["Stage 2 evidence"])
issue("AUD-037", "P3", "CC", "DESIGN-GAP", "Scope drift and dead paths: billing shipped though out of scope; MCP gateway unused; graph workflow_action node still a mock", "Architecture",
      ["backend/app/services/billing_service.py", "backend/app/mcp/**", "backend/app/orchestration/mocks.py:93"], "Billing (PRGD §32.2 out of scope) is a full module; MCP gateway has no production caller; LangGraph workflow_action node is MockWorkflowActionService (the real Action API is separate).",
      "Scope decision recorded; dead code removed or wired.", "Feature accretion.", "—", ["working-notes/ai_rag_static_review.md (AI-16)", "UI text: 'The graph's mock node never writes clinical rows'"], "Maintenance burden; confusing architecture.", "Decide scope (ADR); remove/flag unused modules.", "", 8, "No mock nodes in production graph.", "—", ["AI-16"])
issue("AUD-038", "P1", "CC", "MISSING", "Production platform prerequisites absent (deployment target, TLS, SSO/MFA, monitoring, automated backups, DR)", "DevOps / NFR-003,005,006,010-014",
      ["docker-compose.yml", "compose.stage4.yml", "docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md"], "Only local Compose stacks exist; AWS ap-south-1/Cognito selected on paper but no IaC; no TLS termination, no at-rest encryption config, no SSO/MFA, no alerting/dashboards, backups are manual procedures; agents not independently deployable.",
      "Deployed, monitored, recoverable environment meeting NFRs.", "Project scope was academic/local.", "—", ["RELEASE_SCOPE.md", "docs/mf45-*.md"], "Cannot be operated in production.", "IaC (Terraform/CDK), managed Postgres with PITR, OpenSearch/Qdrant managed or HA, Cognito OIDC, ALB TLS, CloudWatch/OTel, runbooks, DR drills.", "AUD-028, AUD-036", 240, "Staging environment passes NFR checklist and restore drill.", "Infra tests, DR drill.", ["NFR"])
issue("AUD-039", "P2", "RC", "BUG", "Database hardening gaps: TRUNCATE bypasses append-only audit; app connects as owner; 27 unindexed FKs", "Database",
      ["backend/alembic/versions/*audit*", "backend/app/models/audit_event.py:42"], "UPDATE/DELETE on audit_events blocked by trigger (verified) but TRUNCATE succeeded (rolled back); 27 foreign keys lack an index (e.g. audit_events.actor_id); runtime role owns tables.",
      "Least-privilege roles; TRUNCATE revoked/triggered; FK indexes.", "Single owner role design.", "TRUNCATE audit_events as app role.", ["live DB probe (07 report)"], "Audit tampering by app role; slow cascades/joins.", "Separate migration/app roles; REVOKE TRUNCATE; BEFORE TRUNCATE trigger; add indexes.", "", 10, "App role cannot TRUNCATE/ALTER; FK index check passes.", "DB policy tests.", ["BE-29"])
issue("AUD-040", "P3", "CC", "BUG", "Idempotency keys not scoped to caller and retained forever with PHI responses; GET endpoints write", "API",
      ["backend/app/services/idempotency_service.py", "backend/app/models/idempotency_key.py"], "Keys unique per (key, endpoint) only; response bodies stored indefinitely.", "Scope by user; TTL purge.", "Design omission.", "Reuse another user's key.", ["working-notes/backend_core_static_review.md (BE-14, BE-17)"], "Cross-user replay edge cases; PHI retention.", "Add user_id to key scope; TTL job.", "", 6, "Keys scoped and purged after 24 h.", "Tests.", ["BE-14", "BE-17"])
issue("AUD-041", "P3", "CC", "ENHANCEMENT", "Auth hardening: no aud/iss, no server-side revocation/logout, no per-account lockout", "Authentication",
      ["backend/app/security/jwt.py", "frontend/app/api/auth/logout"], "JWT HS256 30-min tokens; logout clears cookie only.", "Revocable sessions, aud/iss, lockout.", "MVP scope.", "—", ["working-notes (BE-21, FE-17)"], "Stolen tokens valid until expiry.", "Token versioning/denylist; adopt IdP (NFR-006).", "AUD-038", 12, "Logout invalidates token.", "Auth tests.", ["BE-21", "FE-17"])
issue("AUD-042", "P2", "CC", "BUG", "Proposal rationale not safety-checked; safety/unknown-kind failures surface as HTTP 500; silent evidence truncation", "AI proposals / summaries",
      ["backend/app/services/clinical_proposal_generator.py:87", "backend/app/services/pre_visit_summary_generator.py:82", "backend/app/services/proposal_validation.py"], "Rationale text bypasses the assertion lexicon; violations → 500; evidence payloads cut mid-text without a marker.", "Typed 422/503; rationale validated; truncation marked.", "Validation only on 'action'.", "—", ["working-notes (AI-10, AI-11, AI-12)"], "Unsafe text or opaque failures.", "Validate rationale; map errors; explicit truncation notes.", "", 10, "Unsafe rationale rejected; no 500s.", "Generator tests.", ["AI-10", "AI-11", "AI-12"])
issue("AUD-043", "P3", "CC", "ENHANCEMENT", "UX/accessibility gaps: no confirmations on irreversible actions, focus bugs, no loading UI", "Frontend (NFR-009)",
      ["frontend/components/proposals/DecisionDialog.tsx", "frontend/app/**/page.tsx"], "Finalize/void/abandon without confirmation; dialog focus lands on disabled button; no loading.tsx. Browser check: inputs labelled, no horizontal overflow at 768 px.", "WCAG 2.1 AA for core flows.", "Not prioritised.", "—", ["working-notes/frontend_static_review.md (FE-15, FE-16, FE-18)"], "Accidental irreversible actions.", "Confirm dialogs, focus management, axe-core CI.", "", 12, "axe-core: 0 serious violations.", "a11y tests.", ["FE-15", "FE-16", "FE-18"])
issue("AUD-044", "P3", "CC", "ENHANCEMENT", "N+1 and duplicate reads (patient names per row, /users/me twice per navigation, history queries)", "Performance",
      ["frontend/lib/patient-names.ts", "backend/app/services/patient_history_service.py"], "Per-row fetches and repeated reads.", "Batched reads.", "Convenience implementation.", "—", ["working-notes (FE-19, BE-27)"], "Latency grows with list size.", "Batch endpoints/joins; request-scoped cache.", "", 8, "Constant query count per page.", "Query-count tests.", ["FE-19", "BE-27"])
issue("AUD-045", "P3", "CC", "BUG", "Record lifecycle inconsistencies: documents editable after encounter closure; PATCH patient full-replace; edit ownership inconsistent", "Domain rules",
      ["backend/app/services/clinical_document_service.py", "backend/app/api/v1/endpoints/patients.py"], "See BE-22/23/26.", "Consistent lifecycle rules.", "Per-module evolution.", "—", ["working-notes/backend_core_static_review.md"], "Data quality.", "Lifecycle guards; PATCH semantics.", "", 12, "Rules tested.", "Service tests.", ["BE-22", "BE-23", "BE-26"])
issue("AUD-046", "P3", "CC", "ENHANCEMENT", "Maintainability hot spots: god classes (886/734 lines), 1,349-line assertion lexicon, 17.7k-line evaluation package", "Code quality",
      ["backend/app/services/patient_intake_service.py", "backend/app/services/workflow_orchestration_service.py", "backend/app/llm/fact_assertion.py", "backend/app/evaluation/"], "Large modules with mixed responsibilities; evaluation code larger than the AI runtime.", "Cohesive modules < 500 lines.", "Incremental accretion.", "—", ["working-notes (BE-28, AI-24)"], "Change risk.", "Extract use-case services; split lexicon data from code.", "AUD-034", 40, "No module > 600 lines in services/llm.", "Existing tests.", ["BE-28", "AI-24"])
issue("AUD-047", "P3", "CC", "BUG", "Production startup coupled to test-safety logic (hard-coded protected test port 5543) and needs DDL privileges", "Backend startup",
      ["backend/app/db/safety.py", "backend/app/db/startup.py", "backend/app/orchestration/runtime.py"], "Runtime code references developer-machine ports; checkpoint setup at startup requires DDL.", "Startup with least privilege; environment-agnostic code.", "Local safety rails embedded in app.", "—", ["working-notes (BE-24)"], "Deployment friction.", "Move safety rails to test harness; run checkpoint migrations as a job.", "AUD-039", 8, "App starts with DML-only role.", "Startup test.", ["BE-24"])
issue("AUD-048", "P3", "CC", "BUG", "Intake flow inconsistencies (duplicate data entry; doctor-facing intake routes unreachable)", "Intake",
      ["frontend/components/PatientIntakeWorkflow.tsx", "backend/app/api/v1/endpoints/patient_intake.py"], "Same data asked twice; intake routes admin-only in practice.", "Single-entry flow.", "Two intake designs coexist.", "—", ["working-notes (BE-25, FE-14)"], "Staff friction.", "Unify manual and interview intake.", "", 12, "Each datum asked once.", "E2E test.", ["BE-25", "FE-14"])
issue("AUD-049", "P2", "CC", "BUG", "Proposal-generation contract not implemented (encounter_limit ignored, encounter_id not scoping evidence)", "AI proposals",
      ["backend/app/services/clinical_proposal_service.py", "backend/app/schemas/clinical_proposal.py:401-411"], "Request fields documented but ignored.", "Honour or remove fields.", "Partial implementation.", "—", ["working-notes (BE-12)"], "Unbounded evidence; misleading API.", "Implement scoping/limits.", "", 4, "Fields change evidence set.", "Service tests.", ["BE-12"])
issue("AUD-050", "P3", "CC", "ENHANCEMENT", "Optimistic concurrency missing on several mutable aggregates; free-text PHI in append-only audit metadata", "Data integrity / privacy",
      ["backend/app/models/*.py", "backend/app/services/audit_service.py"], "Lost-update risk on some entities; PHI copied into immutable audit metadata cannot be erased.", "Version columns; audit stores references not free text.", "Design omission.", "—", ["working-notes (BE-16, BE-18)"], "Lost updates; retention/erasure conflicts.", "Add version columns; minimise audit payloads.", "", 12, "Concurrent PATCH returns 409.", "Tests.", ["BE-16", "BE-18"])
issue("AUD-051", "P3", "CC", "ENHANCEMENT", "AI provenance incomplete and misc AI design issues (proposals lack model id; model chooses document_type; read path may create indexes)", "AI governance",
      ["backend/app/services/clinical_proposal_generator.py", "backend/app/rag/runtime.py"], "Live proposal proposer.llm_model=null; see AI-13, AI-19, AI-20, AI-21, AI-22.", "Full provenance on every AI artefact.", "Partial metadata plumbing.", "—", [EV + "live/probe-b-results.json (B7)", "working-notes/ai_rag_static_review.md"], "Weak model governance.", "Record provider/model/prompt hash on all outputs.", "", 10, "Every AI artefact has model + prompt version.", "Tests.", ["AI-13", "AI-19", "AI-20", "AI-21", "AI-22"])

# ---------------- Feature traceability ----------------
F = []


def feat(rid, name, expected, actual, fe, be, api, db, ai, method, result, status, issues, I_, E_, P_):
    F.append(dict(requirement_id=rid, feature=name, expected=expected, actual=actual, frontend_files=fe,
                  backend_files=be, endpoints=api, database=db, ai_dependencies=ai, test_method=method,
                  test_result=result, status=status, related_issues=issues, implementation_pct=I_,
                  verified_pct=E_, production_pct=P_))


feat("FR-001", "Patient intake & structured validation (manual + AI interview)",
     "Capture typed input, extract structured fields, flag missing mandatory fields, staff confirms, persist, block progression",
     "Manual intake records with validation_status; AI interview (identify → demographics → symptoms → 6 targeted questions → complete) worked live; identity matching detects ambiguity (409); workflow refuses to start without intake.",
     "components/IntakeForm.tsx, PatientIntakeWorkflow.tsx, ProgressiveQuestion.tsx", "services/intake_service.py, patient_intake_service.py, intake_questioning.py",
     "/encounters/{id}/intake-records, /patient-intake/*", "intake_records, patient_intake_sessions", "LLM question wording + answer extraction (fallbacks)",
     "Live API (11 provider calls) + legacy DB tests + browser view", "PASS (interview completed; 1,303-test legacy run includes intake suites)", "WORKING WITH LIMITATIONS",
     ["AUD-022", "AUD-048", "AUD-030"], 90, 80, 50)
feat("FR-002", "Authorized patient record retrieval", "RBAC-filtered history, encounters, reports, meds/allergies; denial audited",
     "Doctor isolation verified (404 non-disclosing); records retrieval agent runs on real Postgres in workflow; denials NOT audited; history rule divergence.",
     "dashboard/patients/[patientId]/*", "services/records_retrieval_service.py, patient_access.py, patient_history_service.py", "/patients, /encounters, workflow node",
     "patients, encounters, intake_records, clinical_documents", "none (records retrieval deterministic)", "Live API RBAC probes", "PARTIAL (denial audit missing)",
     "WORKING WITH LIMITATIONS", ["AUD-007", "AUD-024"], 85, 70, 50)
feat("FR-003", "Hospital knowledge retrieval (Hybrid RAG)", "Semantic + keyword, fusion, rerank, citations; explicit 'no guideline' when none matches",
     "Qdrant + Elasticsearch + RRF + cross-encoder implemented; golden Recall@3 = 1.0, MRR@5 0.90; negatives always evidence_found=true; retrieved passages not cited in drafts.",
     "components/workflow/WorkflowSection.tsx (source evidence list)", "rag/*, services/knowledge_retrieval_agent.py", "/knowledge/retrieve, workflow knowledge node",
     "Qdrant collection, ES index (43 chunks)", "bge-small-en-v1.5, ms-marco-MiniLM-L-6-v2, LLM query generation",
     "Live retrieval (known-answer + negative), golden eval k=1/3/5, connected suite 28/28", "PARTIAL (negative path fails)", "WORKING WITH LIMITATIONS", ["AUD-003", "AUD-002", "AUD-021", "AUD-027"], 85, 65, 30)
feat("FR-004", "Clinical document draft generation", "Structured SOAP/consultation/referral drafts, 'AI-Generated Draft — Not Final' label, citations for every claim",
     "Pipeline runs with real gpt-oss-120b; labels present; but stored drafts lose record-supported content, corrupt abbreviations and contain no citations (4/4 live drafts insufficient).",
     "components/workflow/*", "services/documentation_agent.py, llm/grounding.py, llm/fact_assertion.py", "POST /workflows, GET /workflows/{id}", "document_revisions, LangGraph checkpoints",
     "LLM (documentation_draft.v2), grounding validators", "Live workflows B1/B2/B3 + diagnostic raw-vs-stored comparison + browser", "FAIL (content quality/integrity)",
     "IMPLEMENTED BUT BROKEN", ["AUD-001", "AUD-002", "AUD-005", "AUD-020"], 75, 25, 10)
feat("FR-005", "Human-in-the-loop review & approval", "Inspect sources, edit, approve/reject/regenerate, audited decision; approval → finalized",
     "LangGraph interrupt verified; approve via UI and API; reject+regenerate bounded (max 2) but failed under provider 429; approval creates DRAFTED document, finalize is a separate doctor-only step (admin 403); decisions audited; durable across DB+API restart.",
     "components/workflow/WorkflowReviewActions.tsx, ClinicalDocumentWorkspace.tsx", "services/workflow_orchestration_service.py, clinical_document_service.py", "/workflows/{id}/resume, /clinical-documents/{id}/submit|finalize",
     "clinical_documents, audit_events, checkpoints", "LLM for regeneration", "Live API + browser approve + restart durability", "PASS (semantics differ from PRGD by ADR)", "WORKING WITH LIMITATIONS", ["AUD-005", "AUD-015"], 90, 80, 55)
feat("FR-006", "Follow-up & appointment action proposal", "Validate availability/duplicates/permissions, staff authorizes, execute & confirm; conflict → alternative",
     "Workflow Action API books free slots and creates tasks; conflicting slot rejected (appointment_overlap); no alternative proposed; graph node remains a mock.",
     "components/workflow/WorkflowActionPanel.tsx", "services/workflow_action_service.py, appointment_service.py", "/workflows/{id}/actions, /appointments", "appointments (EXCLUDE constraint), patient_tasks",
     "none", "Live API B5 + overlap 409", "PARTIAL", "PARTIALLY IMPLEMENTED", ["AUD-029", "AUD-037"], 75, 70, 50)
feat("FR-007", "Role-based access control", "Permissions on every screen/record/action; admin cannot approve clinically",
     "Doctor/admin separation verified on audit, users, patients, documents (admin finalize 403); cross-doctor 404; gaps: open registration, admin decides clinical proposals, cross-patient references.",
     "proxy.ts, lib/session.ts", "dependencies/rbac.py, services/*", "all", "users", "none", "Live probes A1/A2/B1/B7 + 199 security acceptance tests", "PARTIAL", "WORKING WITH LIMITATIONS",
     ["AUD-006", "AUD-015", "AUD-013", "AUD-014", "AUD-024"], 85, 80, 50)
feat("FR-008", "Comprehensive audit trail", "Every agent execution, retrieval, output, modification, decision, tool call; append-only; same transaction; admin query/filter/export",
     "Mutation + workflow events recorded in-transaction; UPDATE/DELETE blocked by trigger; filters exist; denials, reads, downloads, LLM/retrieval calls missing; no export; wrong from-state; TRUNCATE not blocked.",
     "dashboard/audit/page.tsx", "services/audit_service.py, models/audit_event.py", "GET /audit-events", "audit_events (+trigger)", "none", "Live DB probes + audit queries", "PARTIAL",
     "PARTIALLY IMPLEMENTED", ["AUD-007", "AUD-039", "AUD-050"], 70, 60, 40)
for rid, name, act, status, iss, i_, e_, p_ in (
    ("EXT-PAT", "Patients CRUD/search", "Admin create/search/update verified; SQLi-safe search; XSS rendered inert", "FULLY WORKING", ["AUD-045"], 95, 90, 65),
    ("EXT-ENC", "Encounters lifecycle", "Create/assign/status transitions verified; status audit 'from' wrong", "WORKING WITH LIMITATIONS", ["AUD-007"], 95, 90, 60),
    ("EXT-APPT", "Appointments with overlap prevention", "Overlap → 409 verified; end<start → 400; foreign encounter accepted", "WORKING WITH LIMITATIONS", ["AUD-013"], 90, 85, 60),
    ("EXT-DOC", "Manual clinical documents & review state machine", "Submit/finalize/reject verified; admin finalize denied", "FULLY WORKING", ["AUD-045"], 95, 85, 60),
    ("EXT-FILES", "Patient file attachments", "Upload/download/delete verified; size limit 413; nosniff; MZ-as-PDF accepted; downloads unaudited", "WORKING WITH LIMITATIONS", ["AUD-018", "AUD-007"], 85, 80, 45),
    ("EXT-MED", "Medication records", "Covered by legacy DB tests (pass); not exercised live", "NOT VERIFIED", ["AUD-014"], 90, 60, 50),
    ("EXT-COUNS", "Counselling sessions", "Covered by legacy DB tests (pass); timezone default bug (static)", "WORKING WITH LIMITATIONS", ["AUD-032"], 90, 60, 50),
    ("EXT-BILL", "Billing (out of PRGD scope)", "Invoice/issue/pay/void verified; void/payment race confirmed", "WORKING WITH LIMITATIONS", ["AUD-012", "AUD-037"], 90, 85, 45),
    ("EXT-PVS", "Pre-visit summary (AI)", "Generated live (4.2 s); displays dropped/unverifiable claims; read not audited", "IMPLEMENTED BUT BROKEN", ["AUD-010", "AUD-007"], 80, 50, 20),
    ("EXT-PROP", "Clinical proposals (AI) + decisions", "Generated live; proposer model null; admin can decide", "WORKING WITH LIMITATIONS", ["AUD-015", "AUD-042", "AUD-049", "AUD-051"], 80, 60, 25),
    ("EXT-KAPI", "Knowledge retrieval API", "Authenticated retrieval verified; /knowledge/health public", "WORKING WITH LIMITATIONS", ["AUD-003", "AUD-028"], 90, 85, 45),
    ("EXT-MCP", "MCP gateway (in-process tools)", "Implemented and unit/integration-tested; no production consumer", "PARTIALLY IMPLEMENTED", ["AUD-037"], 70, 40, 20),
    ("EXT-QUOTA", "Usage controls / quotas", "Login throttle and AI budgets enforced live; lease leak lockout", "IMPLEMENTED BUT BROKEN", ["AUD-004", "AUD-009"], 85, 80, 20),
    ("EXT-EVAL", "AI evaluation harness", "Large offline harness; golden retrieval eval executed; model-quality gating weak", "PARTIALLY IMPLEMENTED", ["AUD-023"], 75, 50, 30),
    ("EXT-REG", "Self-service registration", "Open unauthenticated doctor registration (should not exist)", "IMPLEMENTED BUT BROKEN", ["AUD-006"], 100, 100, 0),
    ("EXT-OCR", "Uploaded report text extraction / OCR / VLM", "Absent: uploads are opaque blobs; corpus is markdown only", "NOT IMPLEMENTED", [], 0, 0, 0),
):
    feat(rid, name, "", act, "", "", "", "", "", "Live API / tests / static", "", status, iss, i_, e_, p_)
for rid, name, act, status, i_, e_, p_ in (
    ("NFR-001", "p95 ≤2 s retrieval, ≤8 s draft", "Retrieval p95 1.8 s single-user, 12.6 s at 10 concurrent; draft 2.3–38 s (cold start 38 s; warm ~4–7 s)", "PARTIAL", 60, 50, 25),
    ("NFR-002", "≥500 concurrent encounters", "Throughput 0.8 retrievals/s; single process", "NOT MET", 20, 10, 5),
    ("NFR-003", "99.5% uptime", "No HA deployment; readiness can wedge (AUD-004)", "NOT IMPLEMENTED", 10, 0, 0),
    ("NFR-004", "Checkpointed recovery, no data loss", "Paused workflow survived DB + API restart and resumed", "WORKING WITH LIMITATIONS", 80, 75, 45),
    ("NFR-005", "TLS 1.2+, AES-256 at rest", "Not configured (local HTTP)", "NOT IMPLEMENTED", 5, 0, 0),
    ("NFR-006", "SSO/OIDC + MFA", "Local password auth only", "NOT IMPLEMENTED", 5, 0, 0),
    ("NFR-007", "RBAC at API and query layers", "Implemented with gaps", "WORKING WITH LIMITATIONS", 85, 80, 50),
    ("NFR-008", "HIPAA-style safeguards", "Partial (audit, RBAC); PHI to external LLM; no encryption config", "PARTIAL", 40, 30, 10),
    ("NFR-009", "WCAG 2.1 AA", "Labels present; focus/confirmation gaps; no automated a11y testing", "PARTIAL", 55, 30, 20),
    ("NFR-010", "Independently deployable agents", "Modular monolith; agents in-process", "NOT IMPLEMENTED", 15, 0, 0),
    ("NFR-011", "Monitoring dashboards", "Per-process /metrics only", "PARTIAL", 25, 20, 5),
    ("NFR-012", "Structured centralized logging", "JSON logs with correlation ids; messages dropped; not centralized", "PARTIAL", 50, 40, 15),
    ("NFR-013", "RPO ≤15 min / RTO ≤4 h", "Manual backup/restore procedures documented; no WAL archiving", "PARTIAL", 25, 15, 5),
    ("NFR-014", "Daily backups + WAL archiving", "Not automated", "NOT IMPLEMENTED", 15, 5, 0),
    ("NFR-015", "UI text externalized (i18n prep)", "Strings inline", "NOT IMPLEMENTED", 5, 0, 0),
    ("NFR-016", "Latest 2 versions of major browsers", "Chromium (built-in pane) only verified", "NOT VERIFIED", 70, 25, 25),
    ("NFR-017", "Tablet ≥768 px", "No horizontal overflow at 768 px; nav collapses", "WORKING WITH LIMITATIONS", 80, 70, 50),
):
    feat(rid, name, "", act, "", "", "", "", "", "Measured / inspected", "", status, [], i_, e_, p_)

# ---------------- Scorecard ----------------
COMPONENTS = [
    ("Frontend", 88, 80, 50, "WORKING WITH LIMITATIONS", "No security headers/CSRF origin checks; error-as-empty; cross-patient detail pages"),
    ("Backend", 90, 85, 55, "WORKING WITH LIMITATIONS", "Lease lockout; header 500s; void/payment race; LLM calls inside transactions"),
    ("API integration (FE↔BE)", 92, 85, 60, "WORKING WITH LIMITATIONS", "No contract tests; hand-written TS types; BFF IP not forwarded"),
    ("Database", 90, 88, 55, "WORKING WITH LIMITATIONS", "TRUNCATE bypass; owner role; 27 unindexed FKs; no automated backups"),
    ("Authentication", 80, 85, 35, "WORKING WITH LIMITATIONS", "Open registration; weak passwords; no MFA/SSO/revocation"),
    ("Authorization", 85, 80, 50, "WORKING WITH LIMITATIONS", "Admin clinical decisions; divergent patient rules; cross-patient refs"),
    ("AI & LLM integration", 85, 55, 20, "PARTIAL", "Drafts lose/corrupt content; 6/31 provider failures w/o backoff; PHI sent"),
    ("RAG pipeline", 85, 65, 30, "WORKING WITH LIMITATIONS", "No relevance threshold; knowledge not cited in drafts; CPU-bound"),
    ("Vector database (Qdrant)", 90, 90, 50, "WORKING", "JWT RBAC + API keys verified; tmpfs/test-only persistence; no backup/HA"),
    ("Search infrastructure (Elasticsearch)", 90, 90, 50, "WORKING", "Auth + least-privilege roles verified; single node; no snapshots"),
    ("Document processing", 45, 40, 20, "PARTIAL", "Markdown corpus only; uploads opaque; no PDF/OCR/VLM"),
    ("Core functionality (FR-001..008)", 81, 62, 40, "PARTIAL", "FR-004 broken; FR-006/FR-008 partial"),
    ("Testing", 75, 60, 45, "PARTIAL", "1,303 DB tests outside CI; no browser E2E; mocks hide contract drift"),
    ("Security", 70, 65, 30, "PARTIAL", "108 HIGH image advisories accepted; no TLS/MFA; audit gaps"),
    ("Performance", 60, 50, 25, "PARTIAL", "RAG 0.8 req/s; p95 12.6 s at 10 concurrent"),
    ("Code quality", 75, 70, 50, "WORKING WITH LIMITATIONS", "316 mypy errors; god classes; ruff clean; 73 tracked pylint debts"),
    ("DevOps", 65, 55, 25, "PARTIAL", "Strong CI; no deployment target, monitoring, alerting, DR automation"),
    ("Documentation", 70, 40, 35, "PARTIAL", "Very extensive but historical/contradictory; low verified accuracy"),
]
WEIGHTS = [  # category, weight, I, E, P, justification
    ("Core functionality", 25, 81.3, 61.8, 39.5, "FR-001..FR-008 weighted (FR-004 ×2, FR-003 ×1.5) from the traceability matrix"),
    ("AI and RAG reliability", 20, 80, 45, 20, "Real integration; output quality/reliability defects (AUD-001..005)"),
    ("Backend and data integrity", 15, 88, 85, 55, "2,700+ backend tests pass; migrations reversible; integrity races"),
    ("Frontend and integration", 10, 88, 80, 50, "Build/lint/types/213 tests; browser flows verified"),
    ("Testing and QA", 10, 75, 60, 45, "Large suites but CI excludes 1,303 DB tests; no E2E"),
    ("Security and privacy", 10, 70, 65, 30, "RBAC/JWT/XSS/SQLi verified; registration/audit/PHI/infra gaps"),
    ("DevOps and reliability", 5, 65, 55, 25, "Hardened images/CI; no production platform"),
    ("Code quality and documentation", 5, 75, 70, 50, "Ruff clean; mypy debt; doc drift"),
]

# ---------------- Roadmap tasks ----------------
T = []


def task(id, stage, pri, desc, issues, files, prereq, approach, outcome, days, accept, tests):
    T.append(dict(task_id=id, stage=stage, priority=pri, description=desc, related_issues=issues, files=files,
                  prerequisites=prereq, approach=approach, expected_outcome=outcome, effort_person_days=days,
                  acceptance_criteria=accept, required_tests=tests))


task("T-00.1", 0, "P1", "Freeze audit baseline and record scope decisions (billing, MCP, FR-005 finalize semantics, roles)", ["AUD-035", "AUD-037"], ["RELEASE_SCOPE.md", "ARCHITECTURE_DECISIONS.md"], "-", "Owner signs ADRs for open scope items; archive historical reports under docs/history.", "Single authoritative scope", 2, "ADRs merged; README current", "Docs link check")
task("T-00.2", 0, "P1", "Bring all backend tests into CI (legacy-db suite) and fix the two orphaned/invalid tests", ["AUD-011"], ["backend/phase12_e2e/ephemeral_environment.py", ".github/workflows/ci.yml", "backend/tests/test_traffic_integration.py"], "-", "Add suite 'legacy' running tests/ with conftest under an owned receipt; engine-bound factory in race test; move instruction test to connected suite; meta-test for unselected files.", "Every test runs in CI", 2, "CI executes ≈2,950 backend tests, 0 unselected", "Meta-test")
task("T-01.1", 1, "P0", "Fix grounding claim segmentation and stop withholding record-supported statements", ["AUD-001"], ["backend/app/llm/grounding.py", "backend/app/llm/fact_assertion.py"], "T-00.2", "Abbreviation-aware segmentation or model-emitted claim spans; whole-sentence withholding; replay tests from captured raw outputs.", "Drafts retain supported facts", 5, "≥95% supported-fact retention on 30-case set; 0 truncated tokens", "Unit + replay + E2E")
task("T-01.2", 1, "P1", "Expire uncertain provider leases; readiness reports degraded AI capacity", ["AUD-004"], ["backend/app/core/traffic.py", "backend/app/llm/client.py", "backend/app/api/v1/endpoints/health.py"], "-", "Lease TTL applies to uncertain leases; ConnectError terminal; /ready 200 with ai_capacity.", "No permanent lockout", 2, "Forced timeout recovers ≤ lease_seconds", "Fake-clock tests")
task("T-01.3", 1, "P1", "Retry/backoff with Retry-After and consistent 503 mapping on start/resume", ["AUD-005"], ["backend/app/llm/structured.py", "backend/app/services/workflow_orchestration_service.py"], "T-01.2", "Exponential backoff + jitter, honour Retry-After, circuit breaker, typed errors.", "Resilient AI path", 2, "429×2 then 200 succeeds", "Mock-transport tests")
task("T-01.4", 1, "P1", "Close public registration; admin invite flow; password policy", ["AUD-006"], ["backend/app/api/v1/endpoints/auth.py", "backend/app/services/auth_service.py"], "-", "Admin-only user creation endpoint + UI; common-password check.", "No anonymous accounts", 1.5, "Unauthenticated register 401/404", "API tests")
task("T-01.5", 1, "P1", "Forward client IP from BFF and configure trusted proxies; per-account lockout; fail-closed APP_ENV default", ["AUD-009", "AUD-025"], ["frontend/app/api/auth/login/route.ts", "backend/app/core/traffic_middleware.py"], "-", "X-Forwarded-For from BFF; TRAFFIC_TRUSTED_PROXIES; lockout table.", "Per-user throttling", 1, "Client A cannot lock out B; unset APP_ENV refuses default secret", "Integration + config tests")
task("T-02.1", 2, "P1", "Make retrieved protocols part of the draft with validated citations", ["AUD-002"], ["backend/app/llm/prompts.py", "backend/app/llm/schemas.py", "backend/app/llm/citation_grounding.py", "frontend/components/workflow/*"], "T-01.1, T-02.2", "Add non-diagnostic 'Protocol guidance' section requiring citation_ids from retrieved set; render citations.", "FR-003/FR-004 acceptance", 6, "≥90% on-topic drafts cite ≥1 retrieved chunk", "Citation tests + live eval")
task("T-02.2", 2, "P1", "Calibrated relevance threshold and explicit 'no guideline found' path", ["AUD-003"], ["backend/app/rag/hybrid.py"], "T-03.1", "Threshold on rerank score; negative set calibration; UI message.", "Negative queries handled", 2.5, "≥95% negatives evidence_found=false", "Negative retrieval tests")
task("T-02.3", 2, "P1", "Complete the audit trail (denials, reads, downloads, AI executions, export, correct from-state)", ["AUD-007"], ["backend/app/services/*", "backend/app/api/v1/endpoints/audit_events.py"], "T-00.2", "Committed read audits; denial events; AI execution events; CSV/JSON export.", "FR-008 met", 4, "Every qualifying event audited once", "Per-event integration tests")
task("T-02.4", 2, "P1", "Ground pre-visit summary narrative strictly on verified claims", ["AUD-010"], ["backend/app/services/pre_visit_summary_service.py", "frontend/components/pre-visit/SummaryNarrative.tsx"], "T-01.1", "Narrative built from verified claims; reconcile gaps; wording.", "Consistent summaries", 2, "No displayed dropped claim", "Service tests")
task("T-02.5", 2, "P2", "FR-006 alternative slot proposal on conflict", ["AUD-029"], ["backend/app/services/workflow_action_service.py"], "-", "Next-free-slot search for doctor.", "FR-006 met", 1, "Alternatives returned", "API tests")
task("T-02.6", 2, "P2", "Authorization & integrity fixes (clinical decisions role, encounter ownership, void lock, header validation, cross-patient pages)", ["AUD-012", "AUD-013", "AUD-014", "AUD-015", "AUD-016", "AUD-024"], ["backend/app/services/*", "frontend/app/dashboard/patients/**"], "T-00.2", "Role+assignment checks; ownership validation; FOR UPDATE; header validation; notFound().", "Integrity holds", 5, "All listed repros fail safely", "API/page tests")
task("T-03.1", 3, "P1", "Model-in-the-loop evaluation: replay corpus, negatives, injection set, version-bump lint", ["AUD-023", "AUD-020"], ["backend/app/evaluation/**", "backend/data/**"], "T-01.1", "Capture live outputs; replay in CI; add 30+ negatives and 20+ injections; prompt hash check.", "Quality regressions caught", 8, "Eval gate fails on AUD-001 regression", "Replay eval")
task("T-03.2", 3, "P1", "PHI minimisation for provider prompts", ["AUD-008"], ["backend/app/services/documentation_agent.py", "backend/app/services/knowledge_retrieval_agent.py"], "-", "Field allow-list; remove direct identifiers; data manifest per call.", "Minimised prompts", 3, "Snapshots contain no identifiers", "Prompt tests")
task("T-03.3", 3, "P2", "Prompt delimiter hardening and intake extraction field guard", ["AUD-020", "AUD-022"], ["backend/app/llm/prompts.py", "backend/app/services/intake_questioning.py"], "T-03.1", "JSON-encoded data blocks; per-field updates.", "Injection resistance", 2, "0 delimiter leaks on adversarial set", "Injection tests")
task("T-03.4", 3, "P2", "Versioned atomic knowledge ingestion with reproducible citations", ["AUD-021"], ["backend/app/rag/ingestion.py", "backend/app/rag/ids.py"], "-", "Alias swap; content hashes; snapshot cited text.", "Consistent KB", 4, "No stale versions retrievable", "Ingestion tests")
task("T-03.5", 3, "P2", "Proposal/summary safety & error mapping; provenance completeness", ["AUD-042", "AUD-049", "AUD-051"], ["backend/app/services/clinical_proposal_*", "backend/app/services/pre_visit_summary_*"], "T-01.3", "Validate rationale; typed errors; record model ids; truncation markers.", "Safer AI artefacts", 3, "No 500s; provenance complete", "Generator tests")
task("T-04.1", 4, "P2", "Database hardening: least-privilege roles, TRUNCATE guard, FK indexes, checkpoint migration job", ["AUD-039", "AUD-047"], ["backend/alembic/versions/*", "backend/app/db/*"], "-", "Migration role vs app role; REVOKE TRUNCATE; indexes; startup without DDL.", "Hardened DB", 3, "App role cannot TRUNCATE; FK index check passes", "DB policy tests")
task("T-04.2", 4, "P2", "Move LLM calls out of DB transactions; atomic checkpoint+domain persistence", ["AUD-026"], ["backend/app/services/workflow_orchestration_service.py"], "T-01.3", "Generate outside tx; persist via idempotent step/outbox.", "No long transactions", 4, "No tx spans provider call", "Concurrency tests")
task("T-04.3", 4, "P3", "Idempotency scoping/TTL, optimistic concurrency, audit payload minimisation, lifecycle guards", ["AUD-040", "AUD-045", "AUD-050"], ["backend/app/services/*", "backend/app/models/*"], "T-00.2", "User-scoped keys + purge; version columns; references not free text.", "Integrity/privacy", 4, "Tests pass", "Service tests")
task("T-05.1", 5, "P2", "Typing ratchet to whole backend; refactor god classes; split lexicon data", ["AUD-034", "AUD-046"], ["backend/app/**"], "T-00.2", "Per-module strict mypy; extract use cases.", "Maintainable codebase", 10, "mypy app clean; no module >600 lines", "mypy gate")
task("T-05.2", 5, "P3", "Documentation consolidation", ["AUD-035"], ["README.md", "docs/**", "reports/**"], "T-00.1", "Current README/architecture/runbook; history archive.", "Accurate docs", 2, "Docs match runtime", "Link check")
task("T-06.1", 6, "P2", "Frontend security headers, CSRF/Origin checks, upload magic-byte validation, body limits", ["AUD-017", "AUD-018", "AUD-019"], ["frontend/next.config.mjs", "frontend/lib/api-proxy.ts", "backend/app/api/v1/endpoints/patient_files.py"], "-", "CSP/XFO/nosniff/HSTS; Origin middleware; sniffing; ASGI body limit.", "Hardened surface", 3, "Header scan + CSRF tests pass", "Security tests")
task("T-06.2", 6, "P2", "Contract-generated TS types + Playwright E2E for 10 core journeys + axe-core", ["AUD-031", "AUD-043", "AUD-030"], ["frontend/**"], "T-02.*", "openapi-typescript; Playwright; error states.", "UI regressions caught", 6, "E2E green in CI", "E2E")
task("T-06.3", 6, "P2", "Dependency/image remediation to zero HIGH for production profile", ["AUD-036"], ["backend/Dockerfile", "frontend/Dockerfile", "backend/constraints-*.txt"], "-", "Upgrade base images and ML stack; rescan.", "Clean images", 3, "0 HIGH/CRITICAL", "Trivy gate")
task("T-06.4", 6, "P3", "Frontend correctness fixes (timezone, pickers, confirmations, N+1)", ["AUD-032", "AUD-033", "AUD-044", "AUD-048"], ["frontend/components/**"], "-", "Local time, search pickers, confirm dialogs, batching.", "Better UX", 4, "Component tests pass", "Component tests")
task("T-07.1", 7, "P1", "Production platform: IaC, managed Postgres with PITR, managed search/vector, TLS, Cognito OIDC+MFA", ["AUD-038", "AUD-041"], ["infra/ (new)"], "T-06.3", "Terraform/CDK on AWS ap-south-1 per reference architecture.", "Deployable staging", 25, "Staging passes NFR-003/005/006/013/014 checks + restore drill", "Infra tests, DR drill")
task("T-07.2", 7, "P1", "Observability: OTel traces/metrics, safe structured logs, dashboards, alerts", ["AUD-028"], ["backend/app/core/logging.py", "backend/app/core/observability.py"], "T-07.1", "Allow-listed log fields; provider status; SLO alerts.", "Diagnosable system", 5, "Provider 429 visible on dashboard", "Logging tests")
task("T-07.3", 7, "P1", "Performance: model-serving worker, async I/O, caching, Redis/Postgres quota store; load tests", ["AUD-027"], ["backend/app/rag/*", "backend/app/core/traffic.py"], "T-04.2", "Separate embedding/rerank service with batching; horizontal API workers.", "NFR-001 under load", 10, "p95 ≤2 s at 50 concurrent retrievals", "k6/Locust in CI")
task("T-08.1", 8, "P1", "Release validation: full E2E, recomputed scorecard, security review, clinical UAT", ["all"], ["reports/"], "Stages 1-7", "Independent re-audit; qualified clinical reviewer sign-off.", "Release decision", 8, "All P0/P1 closed; conjunctive release criteria met", "Full regression")
