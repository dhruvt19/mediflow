# Project completion tracker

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

## Verified evidence

- [x] Frontend production build, strict typecheck and lint pass
- [x] 209 frontend tests pass (one declared opt-in skip)
- [x] 1361 offline backend tests and 14 safety guards pass
- [x] Both current-source images build and isolated API/frontend start
- [x] Browser login, patient/encounter/intake persistence and audit observed
- [x] Five authenticated Qdrant/Elasticsearch integration tests pass
- [x] Fifteen golden queries evaluated with real BGE/reranker
- [x] Real Groq adapter and real knowledge/draft service chain execute with synthetic input

## Remaining work

- [ ] **R01 Confirm and reconcile uncertain provider leases** — P1; owner Backend/operator; dependency: Provider termination evidence; acceptance: Original operator admission and readiness recover; no unsafe quota reset.
- [ ] **R02 Make knowledge replacement failure-safe** — P1; owner Backend/RAG; dependency: None; use disposable indexes; acceptance: Embedding/delete/upsert faults preserve previous active corpus across both indexes.
- [ ] **R03 Make attachment lifecycle consistent with DB commit** — P1; owner Backend/storage; dependency: Choose outbox/tombstone storage contract; acceptance: Row/audit/commit/storage failures cannot strand a catalog row with deleted bytes.
- [ ] **R04 Secure the actual pre-existing search/vector deployment** — P1; owner Operator/security; dependency: Owner maintenance window, backups and rollback; acceptance: Anonymous requests rejected; private binds/TLS/auth and existing index preservation verified.
- [ ] **R05 Repair image assets and provider version resource** — P2; owner Backend/DevOps; dependency: None; acceptance: Built image can read approved corpus and version; default ingestion works on owned indexes.
- [ ] **R06 Complete live-AI provisioning, readiness and retrieval abstention** — P1; owner AI/DevOps; dependency: R01/R02/R05; approved keys/models/corpus and relevance dataset; acceptance: Required artifacts and model identity validated; AI readiness distinguishes unavailable paths; calibrated positive/ambiguous/out-of-domain tests separate relevant evidence from candidates.
- [ ] **R07 Run real-provider browser-to-approved-record/action acceptance** — P1; owner QA/AI; dependency: R06; agreed clinician review semantics; acceptance: Admin intake -> assigned doctor -> grounded draft -> regenerate/reject/approve -> explicit finalization -> separate action, no duplicate side effects; evidence retained.
- [ ] **R08 Resolve dependency advisories and align host/container constraints** — P2; owner Maintainers; dependency: Review compatibility and advisory reachability; acceptance: npm and host Python scans triaged/clean; frozen install and relevant regressions pass.
- [ ] **R09 Publish reviewed CI and establish release gates** — P2; owner Maintainers/DevOps; dependency: User-authorized commit/PR publication; acceptance: Hosted checks pass on exact PR head; build and required connected acceptance are enforced.
- [ ] **R10 Close requirements, operational and quality acceptance gaps** — P2; owner Product/security/operations/QA; dependency: Approved scope/deployment target; R07/R09; acceptance: FR/NFR traceability signed off; audit/export semantics resolved; TLS/SSO/MFA/restore/load/alerts/accessibility and cross-browser acceptance demonstrated where required.

## Feature and verification matrix

| Feature | Required? | Category / implementation | Runtime evidence | Integration | Remaining work |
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
