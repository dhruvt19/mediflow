# MediFlow independent project audit

## Executive conclusion

**The whole project is not verified as working properly, and it is not production-ready.** The codebase is a substantial, functioning academic implementation with meaningful authorization, grounding, idempotency and test engineering. It is more than a visual scaffold. Real retrieval and real LLM-backed query/draft services execute, but operational admission and the disposable deployment prevent claiming an uninterrupted live-AI product workflow. Two conditional data-integrity failures and live infrastructure exposure require attention.

| Metric | Observed assessment |
| --- | --- |
| Project | MediFlow - Phase 12 academic healthcare workflow platform |
| Baseline | e9726a6 + preserved dirty Stage 4 changes |
| Stack | Next.js 16.4.6 / React 19.2.8; Python 3.12; FastAPI; SQLAlchemy/Alembic/psycopg; PostgreSQL 16; LangGraph; Groq OpenAI-compatible adapter; BGE + Qdrant 1.19.1 + Elasticsearch 8.19.3 + cross-encoder; official MCP SDK |
| Inventoried / content-inspected | 825 / 816; targeted substantive review 74 |
| Frontend | Build, types, lint, 209 tests and browser workflow subset PASS |
| Backend | Offline 1361 + 14 guards PASS; full guarded regression {'status': 'PASS', 'tests': 2614, 'passed': 2613, 'failed': 0, 'skipped': 1} |
| Database | Owned migration and CRUD observed; guarded storage preserves protected schemas; production recovery NOT TESTED |
| AI/LLM | Real Groq/service chain PASS under isolated quotas; original operator admission BLOCKED |
| RAG | Real local models and 15-query benchmark PASS; ingestion failure defect; disposable collection missing |
| P0 / P1 findings | 0 / 5 |
| P2 / P3 findings | 10 / 1 |
| Implementation / pending | 79.75% / 20.25% |
| E2E verified | 66.5% planning score; complete real-provider browser chain pending |
| Production readiness | 42.75% planning score; NO, not ready |
| Confidence | Medium overall; direct observations high; remaining scope/effort uncertain |

## Scope, preservation and evidence quality

This is an independent audit of the local working tree on 19 November 2026 (Asia/Kolkata), based on commit e9726a6 plus existing uncommitted Stage 4 changes. Application source, existing reports, environment files and protected databases were preserved. New audit helpers, reports and isolated synthetic test records were created. No commit, push, shared-service maintenance or deployment to a remote environment was performed.

The scoring baseline is the README's current Phase 12 academic demonstration and FR-001 through FR-008 in the draft PRGD. Hospital-grade NFRs are assessed separately under production readiness. Billing/insurance, autonomous diagnosis/prescribing, patient-facing triage, regulatory certification and future mobile/multilingual products are not silently added to required Phase 12 completion. The draft requirements include contradictions; these scores are a transparent planning model, not an exact certified product completion measurement.

All source/configuration/documentation text in the scoped inventory was read programmatically; Python was parsed and local absolute app imports checked. Detailed human-style reasoning targeted critical workflows and substantive excerpts, not every line of all 816 text files. No exhaustive claim of manual review, dead-code elimination, semantic duplicate detection, branch/path coverage or absence of vulnerabilities is made. Generated trees, historical raw evidence, private secrets and binary internals were excluded as recorded in FILE_BY_FILE_AUDIT.md. Findings apply to the tested configuration and snapshots.

## What works and what remains

| Feature | Required? | State | Runtime evidence | Integration | Remaining work |
| --- | --- | --- | --- | --- | --- |
| Login, JWT and two-role RBAC | Yes | A/B: implemented and tested | Browser admin login/logout and unauth redirect; role tests | Configured JWT/password and scoped API checks | Full SSO/MFA is a production NFR |
| Patient registry and demographics | Yes | A: verified subset | Created in browser; survives reload; audit row shown | Real Next BFF -> FastAPI -> PostgreSQL | Broader usability/cross-browser validation |
| Encounter assignment and manual intake | Yes | A: verified subset | Created assigned encounter and intake in browser | Real persistence | Complete doctor document browser rehearsal |
| Progressive intake, extraction and transfer | Yes | B: implemented | Guarded backend tests; real live interview not rehearsed | LLM wording/extraction with deterministic fallback | Live interview and transfer acceptance |
| Authorized record retrieval | Yes | A/B | Guarded API/DB coverage | SQLAlchemy through encounter authorization | Full PRGD dedicated retrieval audit coverage |
| Hospital knowledge parsing/chunking/ingestion | Yes | C/D: defect found | Live test ingestion passes; injected failure loses prior chunks | Qdrant + Elasticsearch independent writes | A02 atomic replacement; A05 image assets |
| Hybrid RAG with real encoder/reranker | Yes | B/C: positive retrieval verified, negative behavior incomplete | All 15 goldens across four strategies; out-of-domain case incorrectly marks evidence found | Real local models and existing synthetic indexes | A16 relevance/abstention, model fingerprint, performance and index lifecycle hardening |
| Real LLM provider transport | Yes | B/F | Real Groq JSON call PASS with isolated quotas | Normal operator admission FAIL before network | Reconcile uncertain leases safely |
| Knowledge query + grounded draft agents | Yes | B | Actual two-agent service chain PASS; four validated draft sections | Real provider and real retrieval; synthetic input | Browser, DB persistence, approval/action together with provider |
| Review, reject, regenerate and finalize | Yes | B | Backend lifecycle/grounding tests | Graph approval drafts; submit/finalize separate | End-to-end live clinician rehearsal; reconcile FR-005 |
| Durable graph/checkpoints/recovery | Yes | B | Guarded suites; no destructive legacy lifecycle | PostgreSQL checkpointer separate from domain transaction | Operational fault drills/load and release acceptance |
| Deterministic follow-up/task/action API | Yes | B | Backend action tests | Explicit request; graph action node remains MOCK | Live browser action after human review |
| MCP read capabilities | Current scope | B | Gateway/SDK tests in guarded regression | Closed in-process read registry, not autonomous LLM-selected writes | Do not expose caller metadata trust boundary as remote auth |
| Append-only audit trail | Yes | B/C | Browser patient.created and backend transaction tests | DB trigger + domain transaction events | Complete all-event/export requirement and retention evidence |
| Attachments and medication records | Current extensions | B/D | Guarded tests; file deletion failure reproduced | Local opaque bytes; no automatic document-to-RAG ingestion | A10 database/file transaction boundary; real upload browser check |
| Pre-visit narrative and proposals | Current extensions | B | Degraded summary observed in browser; backend tests | LLM generators guarded, deterministic context survives missing key | Real live narrative/proposal E2E acceptance |
| Appointments | Yes | B | Backend overlap/idempotency coverage | Internal PostgreSQL scheduler | External calendar integration is not current requirement |
| Billing/counselling | No / extensions | G for PRGD scoring | Present with tests | Local records, no payment gateway/insurance claim integration | Not counted as missing mandatory scope |
| Containers and isolated startup | Yes | B | Both images build; migrated owned DB; services healthy | Non-root services and loopback dedicated stack | Packaging fixes and AI artifact provisioning |
| Hosted CI and hospital operations | Release requirement | C/F | Local checks executed; hosted run not verified | Uncommitted workflow; process-local metrics | Hosted gates, TLS/SSO/MFA, restore drill, monitoring/load acceptance |

## Frontend assessment

The App Router frontend has real pages for patients, encounters, intake, documents/review, appointments and record extensions, with same-origin BFF routes. Dashboard totals are fetched from scoped backend list endpoints; they are not hardcoded success charts. Forms use mutation/idempotency helpers, transport deadlines, loading and error states. Session tokens remain in httpOnly cookies, and the backend validates current users. Strict TypeScript, ESLint and the production build pass.

Browser execution verified required-field sign-in validation, admin login, navigation, patient creation and persistence after reload, the matching audit event, encounter assignment and manual intake capture. The real container's AI summary degraded visibly and draft generation displayed an error rather than inventing success. Logout and unauthenticated dashboard redirect worked. No console errors were captured in inspected transitions; this is not a claim about every route or network request. A full responsive/device, accessibility and latest-two-version Chrome/Edge/Firefox/Safari matrix was not executed. Name lookup makes a bounded extra request per unique patient; list pagination bounds load but may still merit a batched endpoint under realistic scale. No frontend semantic dead-code audit or performance profiling was exhaustive.

## Backend and data assessment

The application is a modular monolith, not independently deployed agent microservices. FastAPI endpoints inject services; services use SQLAlchemy repositories/models. Pydantic validates inputs; JWT plus active-user lookup, role checks and encounter/patient scoping enforce permissions. Idempotency, optimistic document versions, scheduling constraints and append-only audit triggers provide substantive safeguards. Request/provider budgets and fail-closed quota readiness exist, but quotas are single-host SQLite and stale uncertain leases currently limit the operator path.

Owned disposable schema migration and actual browser CRUD succeeded. Broad DB/authorization tests run through the explicit acceptance harness, not ordinary protected-DB conftest lifecycle. PostgreSQL checkpoint writes and domain transactions are separate; recovery/action tests are necessary, and their scoped evidence must not be generalized to every crash scenario. Attachment bytes are opaque local files; no OCR or automatic clinical fact extraction from uploads is claimed. A10 exposes a concrete cross-store transaction failure. Backup/WAL automation, independent restore and RPO/RTO were not verified by this audit. Existing shared databases and the protected 5543 instance were not migrated or reset.

## AI and LLM verdict

The development configuration selects Groq openai/gpt-oss-120b through a real OpenAI-compatible adapter. A key is present (never printed); the isolated synthetic JSON request reached the real provider, returned the requested JSON and reported 284 total tokens in one 1.422-second sample. The actual knowledge query agent -> local hybrid retrieval -> actual documentation agent also completed under an isolated quota store with synthetic in-memory records. Five passages reached the pipeline, and the draft passed the app's schema/grounding checks with four sections and document_insufficient=true. This is service-level proof, not persistence/human-review/clinical-quality proof.

The same ordinary operator adapter using the original store was rejected before network dispatch: three uncertain leases occupy its three user slots. The audit did not reconcile them or bypass the original app store. The temporary quota store isolates adapter testing and does not fix or validate original admission. Different doctor identities may have different remaining quota; not every user is proven blocked. A real provider connection is therefore verified, but a complete live provider browser-to-finalized-record/action workflow remains unverified. The production-like disposable container deliberately receives no provider key, and its actual UI generation failure is expected under that configuration.

Structured output is validated with bounded retries, token/input limits, provider timeouts and explicit errors. Citation/patient evidence grounding is deterministic and bounded English logic, not a universal clinical entailment system. Prompt delimiters and adversarial regressions provide defenses, not a guarantee against all prompt injection or hallucinations. Current policy/claims cannot be certified clinically from synthetic tests. Real progressive intake wording/extraction, pre-visit narrative, proposal generation and alternative provider modes were not all independently exercised live.

## RAG verdict and measured quality

The controlled .md/.txt corpus has frontmatter/path checks, deterministic chunks/IDs, local normalized BGE embeddings, Qdrant semantic retrieval, Elasticsearch BM25, reciprocal-rank fusion and a local cross-encoder reranker. The test path does not silently substitute a production fake. Five authenticated disposable backend integration tests pass with hash embeddings/fake generation; independent real-model retrieval and the golden evaluation remove that limitation for retrieval itself.

All 15 bundled golden queries were evaluated across lexical, semantic, hybrid and hybrid+rerank. At K=5, hybrid+rerank recorded Recall=1.000, repository-defined Precision=0.2533 and MRR=0.900. Semantic-only MRR=0.9333 on this small set; reranking did not improve MRR here. Small, sparsely labeled synthetic goldens are not a hospital-domain benchmark, and low precision under these labels does not by itself establish unsafe answers. A15 documents the metric denominator difference. The first cold real retrieval took 131 seconds including imports/model loading; a corrected fresh-process metadata run took about 49.8 seconds (retrieval metadata ~49.1 seconds). A real query-agent/retrieval sample took 57.5 seconds and the subsequent draft agent 4.5 seconds. These are individual local samples under concurrent audit load, not p50/p95 or an SLA result. No cost-per-encounter or answer-faithfulness rate was invented.

Key remaining weaknesses: atomic replacement A02, missing index/model readiness A07, model fingerprint A09, container corpus A05, and no demonstrated relevance threshold/no-match behavior over an unlabeled out-of-domain set. Hybrid search executes backends sequentially, despite the draft requirement's parallel wording. Document version deletion/update behavior needs fault-based lifecycle acceptance. There is no proof that every plausible chatbot answer is grounded merely because retrieval succeeds.

## Agent and tool assessment

LangGraph uses durable checkpoints and a real human-review interrupt with bounded regeneration. Record retrieval is real PostgreSQL code; knowledge and documentation agents have real provider-backed paths. The workflow_action graph node is intentionally a mock. Real task/appointment/communication actions occur only through a separate deterministic, explicitly authorized API with domain transaction/audit/idempotency checks. Do not count graph completed as evidence of a real side effect. MCP implements closed read capabilities and official SDK handling over existing authorization; it is not an autonomous remote multi-agent mutation system. Expanding this trust boundary requires an explicit design and authentication review, not simply wiring the LLM to write tools.

## Security, deployment and operational readiness

Positive controls include current-user role checks, non-disclosing resource scoping, password byte-limit handling, JWT claim validation, protected database guards, bounded payload/provider budgets, structured safe error handling, non-root application images and loopback bindings in the isolated stack. Real isolated Elasticsearch authentication rejects anonymous/invalid users and forbidden scopes. No secret values are included in this bundle, and no actual .env file was found in tracked config paths checked by git ls-files.

The running historical Elasticsearch/Qdrant services still accept anonymous requests and bind all interfaces; firewall reachability was not tested. Source Compose changes alone do not remediate them. Seven moderate npm affected entries and one host Python advisory remain; the built container already patches dnspython. The final API image is incomplete for its own default ingestion/OpenCode metadata paths. The current /ready signal does not mean AI can generate. CI source exists locally but is uncommitted/untracked and no new hosted run was verified. Production builds and connected release acceptance are not in the inspected two-job CI definition. Process-local JSON metrics are not a monitored multi-instance service, and SQLite quotas do not support multi-host enforcement.

Hospital NFRs still require a defined identity/TLS boundary, backup and WAL policy with restoration evidence, centralized monitoring and alert delivery, realistic load/latency budgets, accessibility/cross-browser proof, and clinical UAT. Their absence prevents a production-ready conclusion. Regulatory certification, autonomous diagnosis/prescribing, insurer processing and external calendars are not implied required additions to this academic phase.

## Agent transition and historical comparison

Git history is available on master with origin/master; the snapshot is e9726a6 (Stage 3 auth/workflow durability/acceptance), preceded by ed21ce8 (Stage 2 grounding/disposable workflow), frontend transport/Next upgrade, backend grounding/traffic controls and protected-DB safety commits. Current Stage 4 work adds Dockerfiles, owned stack/operator scripts, dependency constraints, offline CI guards, workflow definitions and observability/authenticated-search changes; the working-tree record preserves which were modified/untracked. These are confirmed repository changes, not attribution to a particular AI agent. Git does not establish which human/agent authored every transition or whether a reported prior success remains valid. This audit did not invent a pre-transition architecture or declare a regression without comparing an actual prior behavior. Newly found defects may predate the latest agent transition.

## Completion methodology

| Required capability | Weight | Implementation % | E2E verification % | Production % | Evidence / limitation |
| --- | --- | --- | --- | --- | --- |
| Authentication and encounter-scoped RBAC | 12 | 100 | 75 | 50 | JWT/password/RBAC tests; no hospital SSO/MFA |
| Patients, encounters and manual intake | 12 | 100 | 100 | 75 | Browser writes, reload, audit; guarded API/DB tests |
| Progressive intake and encounter transfer | 8 | 75 | 50 | 25 | Implemented bounded state/LLM fallback; no complete live interview rehearsal |
| Clinical documents, review and regeneration | 15 | 100 | 75 | 50 | Backend lifecycle/grounding tests; real approved browser chain pending |
| Hybrid RAG and ingestion | 15 | 50 | 50 | 25 | 15 positive goldens; ingestion loss and out-of-domain evidence defects |
| LLM generation and grounding | 13 | 75 | 50 | 25 | Real query/retrieval/draft service chain; configured operator quota blocked |
| Durable orchestration, actions and MCP | 10 | 75 | 75 | 50 | Checkpoint/action tests; graph action deliberately mocked, API separate |
| Audit trail and data integrity | 5 | 50 | 50 | 50 | Append-only domain events; file/DB integrity and full audit/export gaps remain |
| Frontend workflows and usability | 5 | 100 | 75 | 50 | 209 frontend tests, build/types/lint, browser subset |
| Testing, packaging and operations | 5 | 50 | 50 | 25 | Container builds and offline CI; required image paths fail, hosted checks pending |

Functional implementation completion = sum(weight x implementation)/100 = **79.75%**. Remaining implementation criteria = **20.25%**.

Verified end-to-end completion = **66.5%**; not fully E2E verified = **33.50%**. Production readiness = **42.75%**; remaining readiness criteria = **57.25%**.

Scores use 100 = implemented and verified at that criterion, 75 = substantial verification with noncritical remaining work, 50 = meaningful partial functionality/verification or essential failure behavior still incomplete, 25 = initial/scaffold-level proof, 0 = absent/nonfunctional. The three columns evaluate different criteria: passing service/unit tests can support implementation without proving a full real-provider browser journey. Importance weights derive from the core clinical draft/review and knowledge flows; they are engineering judgments. Percentages are not fractions of files, staff-hours, calendar time or clinical safety. Confidence: medium overall; high for observed build/test/probe results, lower for completeness beyond the agreed Phase 12 scope. Changing weights, requirements or acceptance criteria changes these estimates. No numeric error bar is justified by this local assessment.

## Consolidated findings

| ID | Priority | Finding | Current status |
| --- | --- | --- | --- |
| A01 | P1 | Configured operator AI admission is blocked by uncertain provider leases | Confirmed current operational blocker |
| A02 | P1 | Failed re-ingestion removes existing knowledge before embedding succeeds | Confirmed safe failure reproduction |
| A03 | P1 | Existing shared search/vector services allow anonymous access on all-interface bindings | Confirmed; shared resources intentionally unchanged |
| A04 | P1 | The disposable production deployment cannot complete the real AI workflow as configured | Confirmed configuration/deployment gap |
| A05 | P2 | Container ingestion command lacks its default corpus | Confirmed image execution failure |
| A06 | P2 | OpenCode provider version lookup fails in the built container | Confirmed helper failure; full OpenCode dispatch not attempted |
| A07 | P2 | Health signals report success while knowledge initialization is missing | Confirmed HTTP behavior |
| A08 | P2 | Dependency scans find moderate npm issues and vulnerable host dnspython | Confirmed scanner findings; exploitability unverified |
| A09 | P2 | Vector index compatibility checks dimension without embedding-model identity | Confirmed missing invariant; failure scenario not executed |
| A10 | P1 | Attachment deletion loses bytes before the database transaction succeeds | Confirmed safe failure reproduction |
| A11 | P2 | Full PRGD audit and approval semantics exceed or conflict with current Phase 12 scope | Confirmed scope/documentation mismatch |
| A12 | P2 | Local CI implementation has no matching hosted quality run | Protection verified; matching hosted quality run absent from returned history |
| A13 | P2 | Production non-functional requirements remain largely unverified or absent | Production gaps; capacity and recovery metrics NOT TESTED |
| A14 | P3 | Documentation drift and static-analysis debt remain | Confirmed static-analysis failure and documentation drift |
| A15 | P2 | Precision metric uses returned-result count rather than fixed K | Confirmed metric definition difference |
| A16 | P2 | Out-of-domain retrieval is incorrectly marked as evidence found | Confirmed real-model negative case |

## Recommended first actions

1. Preserve provider evidence and reconcile uncertain leases only after confirmed termination.
2. Fix failure-safe RAG replacement and prove old corpus survival under faults.
3. Fix attachment deletion/commit atomicity and recovery.
4. Coordinate security maintenance for actual shared Elasticsearch/Qdrant.
5. Repair image assets/version lookup and provision the complete isolated AI stack.
6. Make AI readiness reflect missing models, indexes and provider configuration.
7. Execute a full real-provider synthetic browser -> persisted draft -> human review -> finalization -> explicit action rehearsal.
8. Resolve dependency advisories and align host/image installations.
9. Publish reviewed CI changes and retain hosted checks on the exact release head.
10. Reconcile FR/NFR acceptance and prove operational recovery, monitoring, performance and usability requirements.

## Final release decision

**NO - not production-ready.** A strong academic implementation and passing test suites coexist with operational/packaging/integrity gaps. Approximately 20.25% of weighted implementation criteria remain, 33.50% are not fully E2E verified, and 57.25% of weighted production criteria remain. These measure different things and must not be collapsed into one completion claim. No exact engineering effort or clinical readiness percentage is defensible from the supplied requirements and this local test environment alone. See PROJECT_ROADMAP.md and PROJECT_COMPLETION_TRACKER.md for concrete acceptance tasks.

The raw evidence directory is audit/2026-11-19-independent. Prior reports were not overwritten. The full file matrix, reconstructed seven-diagram architecture, error reproductions, command ledger and executive PDF accompany this report.

## Additional executed verification and preservation

The separate deeper Pylint run exited 30 with 84 diagnostics: 32 warnings, 38 refactor, 11 convention and three error-category reports. Its 9.94/10 is the tool's lint rating, not an overall project-quality or production-readiness score. The three E reports concern dynamic Pydantic model_fields inference and os.O_DIRECTORY behind a non-Windows guard; neither was reproduced as a runtime defect. A genuine unused variable, an evaluation-module cyclic dependency and complexity/exception-handling debt remain for triage. Ruff passing does not imply Pylint passing.

Ten isolated runtime checks passed, including Elasticsearch restart persistence, readiness 200 -> 503 -> 200 during owned database stop/recovery, Docker unhealthy detection, graceful API exit 0 and restart recovery, non-root UID and no known configured secret values in API logs. These operations affected only the labelled disposable stack; it was then stopped with volumes retained. This is local fault-recovery evidence, not a production backup/PITR restore demonstration.

The GitHub connector could not access the repository for these checks (404), so read-only authenticated GitHub CLI queries were used. They independently confirmed required frontend/backend contexts, strict freshness and administrator enforcement on master. The returned Actions history contained one earlier dependency-graph update and no matching run of the current local quality workflow. No workflow was published, and no repository settings were changed.

The exact-match scan compared nine distinct configured secret values across the scoped source/report/evidence text selection and found no matches. This is not a universal entropy or Git-history secret scan. All content-hashed inventory files remained byte-identical after execution. The only new working-tree paths are audit deliverables; the pre-existing source changes were preserved. See secret-scan.json, preservation-check.json and the final Git status in the evidence directory.

## Final negative retrieval check

A real-model query about lunar-rover bearing maintenance returned five hospital-policy passages and evidence_found=true. Returned policies concerned CLABSI, opioid PCA monitoring, NPO procedures, medication administration and fall prevention, not rover maintenance. The cause is the metadata assignment evidence_found=bool(passages), with no calibrated relevance/abstention decision. Downstream grounding may still suppress unsupported draft claims; no harmful clinical answer was generated in this probe. The positive 15-query benchmark does not close this negative case. See A16 and out-of-domain.json.

The final conservative score gives 50 rather than 75 to RAG/ingestion, audit/data integrity and packaging where essential failure behavior remains incomplete. Provisional progress scores were refined after the negative-case review. The final documented weights/criteria, not provisional commentary, determine the delivered assessment.
