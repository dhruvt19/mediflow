# Prioritized completion roadmap

This is an independent audit of the local working tree on 19 November 2026 (Asia/Kolkata), based on commit e9726a6 plus existing uncommitted Stage 4 changes. Application source, existing reports, environment files and protected databases were preserved. New audit helpers, reports and isolated synthetic test records were created. No commit, push, shared-service maintenance or deployment to a remote environment was performed.

The scoring baseline is the README's current Phase 12 academic demonstration and FR-001 through FR-008 in the draft PRGD. Hospital-grade NFRs are assessed separately under production readiness. Billing/insurance, autonomous diagnosis/prescribing, patient-facing triage, regulatory certification and future mobile/multilingual products are not silently added to required Phase 12 completion. The draft requirements include contradictions; these scores are a transparent planning model, not an exact certified product completion measurement.

All source/configuration/documentation text in the scoped inventory was read programmatically; Python was parsed and local absolute app imports checked. Detailed human-style reasoning targeted critical workflows and substantive excerpts, not every line of all 816 text files. No exhaustive claim of manual review, dead-code elimination, semantic duplicate detection, branch/path coverage or absence of vulnerabilities is made. Generated trees, historical raw evidence, private secrets and binary internals were excluded as recorded in FILE_BY_FILE_AUDIT.md. Findings apply to the tested configuration and snapshots.

| Task | Action | Priority | Dependencies | Effort | Acceptance criteria | Suggested owner | Finding |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R01 | Confirm and reconcile uncertain provider leases | P1 | Provider termination evidence | Unknown until provider evidence is available | Original operator admission and readiness recover; no unsafe quota reset | Backend/operator | A01 |
| R02 | Make knowledge replacement failure-safe | P1 | None; use disposable indexes | 1-3 engineer-days, provisional | Embedding/delete/upsert faults preserve previous active corpus across both indexes | Backend/RAG | A02 |
| R03 | Make attachment lifecycle consistent with DB commit | P1 | Choose outbox/tombstone storage contract | 1-3 engineer-days, provisional | Row/audit/commit/storage failures cannot strand a catalog row with deleted bytes | Backend/storage | A10 |
| R04 | Secure the actual pre-existing search/vector deployment | P1 | Owner maintenance window, backups and rollback | Unknown; environment dependent | Anonymous requests rejected; private binds/TLS/auth and existing index preservation verified | Operator/security | A03 |
| R05 | Repair image assets and provider version resource | P2 | None | 0.5-1 engineer-day, provisional | Built image can read approved corpus and version; default ingestion works on owned indexes | Backend/DevOps | A05 A06 |
| R06 | Complete live-AI provisioning, readiness and retrieval abstention | P1 | R01/R02/R05; approved keys/models/corpus and relevance dataset | Unknown until access and calibration set are agreed | Required artifacts and model identity validated; AI readiness distinguishes unavailable paths; calibrated positive/ambiguous/out-of-domain tests separate relevant evidence from candidates | AI/DevOps | A04 A07 A09 A16 |
| R07 | Run real-provider browser-to-approved-record/action acceptance | P1 | R06; agreed clinician review semantics | 1-3 engineer-days for synthetic rehearsal; clinical UAT unknown | Admin intake -> assigned doctor -> grounded draft -> regenerate/reject/approve -> explicit finalization -> separate action, no duplicate side effects; evidence retained | QA/AI | A04 A11 |
| R08 | Resolve dependency advisories and align host/container constraints | P2 | Review compatibility and advisory reachability | 0.5-2 engineer-days, provisional | npm and host Python scans triaged/clean; frozen install and relevant regressions pass | Maintainers | A08 |
| R09 | Publish reviewed CI and establish release gates | P2 | User-authorized commit/PR publication | 0.5-1 engineer-day after publication approval | Hosted checks pass on exact PR head; build and required connected acceptance are enforced | Maintainers/DevOps | A12 |
| R10 | Close requirements, operational and quality acceptance gaps | P2 | Approved scope/deployment target; R07/R09 | Unknown; multi-disciplinary | FR/NFR traceability signed off; audit/export semantics resolved; TLS/SSO/MFA/restore/load/alerts/accessibility and cross-browser acceptance demonstrated where required | Product/security/operations/QA | A11 A13 A14 A15 |

## Execution order

Stage 1: R01-R04 address current admission, data integrity and running-service exposure. R04 requires coordinated shared-service maintenance; this audit does not grant that rollout authority.

Stage 2: R05-R07 repair image completeness, provision real model/index dependencies and prove a complete real-provider workflow. Do not connect a mock action node to live tools solely to make a diagram look complete; keep explicit confirmation and transactional action semantics.

Stage 3: R08-R09 resolve dependency drift and publish repeatable release checks. Refactor long modules only after the functional baseline is preserved. Reconcile metric definitions and expand sparse/no-evidence and adversarial cases.

Stage 4: R10 establishes the hospital release boundary. Run realistic mixed-query latency/load tests (warm/cold p50/p95 with sample sizes), backup/PITR restore drills, per-worker alerts and clinical UAT. No exact date or combined effort is defensible until these requirements and external dependencies are agreed. Estimates above are bounded engineering judgments for inspected local changes, not delivery commitments.
