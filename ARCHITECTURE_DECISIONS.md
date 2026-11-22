# Stage 0 architecture decision register

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](docs/stage-0/SOLE_OWNER_APPROVAL.md).


Version S0-RC-2, 19 November 2026. **Original ADR analysis is retained below; current engineering dispositions are in the appended closeout. No human approval is invented.** Named stakeholder identities are unassigned. Approval requires the signature evidence in [release scope](RELEASE_SCOPE.md). Observed implementation is not approval of intended architecture. PRGD sections refer to the unchanged [extracted source](docs/stage-0/PRGD_EXTRACT.md).

## Observed architecture

Next.js App Router UI → same-origin route handlers/BFF → FastAPI `/api/v1` → injected services → SQLAlchemy repositories → PostgreSQL. JWT current-user lookup and backend role/assignment checks are the authority; frontend navigation is a presentation boundary. LangGraph executes in the API process with PostgreSQL checkpoints; generated revisions and domain rows use separate request transactions. Knowledge retrieval uses local embeddings, Qdrant, Elasticsearch, fusion and reranking; LLM adapter uses configurable OpenAI-compatible HTTP. MCP is a closed **in-process read** capability gateway, not a separately authenticated remote service. Attachments are opaque local files, not RAG documents; traffic admission is local SQLite. Docker packages frontend/API/search/database, not individual agents.

Evidence: `backend/app/main.py`, `dependencies/`, `api/v1/router.py`, `services/`, `orchestration/graph.py`, `orchestration/runtime.py`, `rag/`, `llm/client.py`, `mcp/`, `workflow_actions/`, `frontend/lib/session.ts`, `frontend/app/api/`, Dockerfiles and Compose files. [Route inventory](docs/stage-0/route-inventory.json) provides exact handlers/line references. Static inspection does not prove runtime properties.

## ADR-S0-001 — Role and patient-access contract

Source conflict: PRGD §5.3 P0140–P0145 and FR-007 define Doctor/Administrator; §6.3 P0162 requires at least four roles without defining the other roles. `models/enums.py:UserRole`, `models/user.py`, `dependencies/auth.py`, `dependencies/rbac.py` and `frontend/lib/session.ts` implement doctor/admin. `frontend/components/layout/nav.ts` restricts patient directory/intake/audit navigation to admin; documents/encounters/appointments are visible to both with server-side operation restrictions.

Current policy: current active database user resolved from verified JWT; clinical document mutation routes require doctor plus encounter scoping; graph approve/regenerate and real workflow action require assigned doctor. Admin can inspect and **terminate/reject a graph workflow** but cannot approve a clinical document. PatientAccessService allows care relationship through an assigned encounter **or non-cancelled appointment**, while PRGD BR-04 says active-encounter assignment. Review whether prior/non-active relationships and administrator-wide reading meet minimum-necessary policy. JWT/password is not SSO/MFA; user creation/role management is not a full hospital RBAC console.

Recommendation: retain two roles for the academic release and explicitly amend §6.3 after PO/CR approval; document exact care-relationship policy and whether admin graph rejection is acceptable. Production fine-grained access/SSO remain mandatory or require a separately approved release-scope amendment. Alternative: define a four-role permission matrix and migration/backfill/session/UI/test plan before implementing. Rejected: invent nurse/receptionist roles or treat navigation hiding as security. Owners: PO accountable, TL responsible, CR+Security approval. Deferred: production federation and role expansion until explicit authorization. Resolve A11 and related A13. No schema/UI/auth behavior changed.

Additional observed extension boundary: clinical proposal decision endpoint uses require_any_role and patient visibility, so admin may accept/reject/modify a proposal projection. This is not clinical-document approval and does not execute actions, but clinician-only terminology requires explicit D01/D07 reconciliation. Do not describe this endpoint as doctor-only based on its docstring.

## ADR-S0-002 — Review, approval, finalization and action meaning

PRGD FR-005 P0219–P0221 says Approve → Finalized; §§19,23,24 and BR-01/02 require human control. Current graph approval persists a **drafted** ClinicalDocument (`WorkflowOrchestrationService._persist_approved_draft`) then reaches completed through a mock action node. Manual submit/finalize remain separate. Action gate requires graph approve and matching persisted document, **not finalized status or a content version bound to the approved revision** (`workflow_actions/approval.py`). This allows local action authorization before manual finalization under current semantics; later edits/rejection are not explicitly invalidated by that gate. This is a static contract risk, not a newly reproduced exploit.

Recommendation for review: keep distinct AI-draft acceptance and clinical finalization, label them unambiguously, and require finalized content/version plus fresh explicit human confirmation for consequential actions. Amend FR-005 and UI only **after** PO/CR choose the model; implement gate/version tests later under the approved contract. Alternative: make graph approval atomically finalize exact reviewed content and audit it, then require independent action confirmation. Neither is approved. Rejected: graph completion as clinical approval or external delivery proof; auto-finalize solely to make a test green; silently unify all state enums.

Complete as-is and proposed transition semantics are in [state contract](docs/stage-0/STATE_MACHINES.md). Owner: CR accountable; TL responsible; PO approves terminology/behavior; Security reviews authorization. Clinical source immutability, rejection/reopen limits, cancellation, content-version binding and stale action invalidation need recorded decisions. No product state/terminology or original PRGD changed.

## ADR-S0-003 — Deployment target and release track

PRGD §29.1 P0777–P0779 calls production hospital deployment future/out of phase; current request seeks production preparation. Choose explicitly between synthetic academic staging and patient-data production. No verified hosting provider, hospital, region, network account, object store, IdP, central logging or recovery operator is approved in repository records. Docker local stack is implementation evidence, not a selected hospital architecture.

Recommendation: release only an isolated synthetic staging demonstration until production controls/signatures exist; preserve all production NFR gaps. Production candidate topology: TLS edge → private BFF/API → private PostgreSQL/search/storage with least-privilege identities, egress-controlled approved provider and central redacted audit/observability. Provider, region/residency, availability zone strategy, sizing, ingress/egress, database/storage services and backups remain **TBD, not approved**. Alternatives: managed hospital-approved hosting or hospital-private deployment, compare residency/cost/operations during approval. Rejected: public search ports, shared dev DB, or Docker Desktop as production evidence. Owners: PO accountable release track; SRE responsible topology; TL/Security/CR/Privacy approve. Specific pending fields and threat controls in [boundaries](docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md).

## ADR-S0-004 — Provider and data trust boundary

PRGD §28.1 proposes Claude; source Settings defaults to Gemini and configurable HTTP transport; prior independent audit exercised Groq `openai/gpt-oss-120b`. These are three different sources, not a frozen provider choice. No production provider/model/version, data-use agreement, training/retention/region policy or PHI authorization is approved. No provider was called during Stage 0.

Recommendation: exact provider endpoint/model revision, prompt/corpus/embedding/reranker identities, timeout/retry/token budgets and evidence per release; use synthetic input until legal/security/clinical approval. Missing provider, quota or grounding failures fail visibly; no unapproved provider/model fallback or credential bypass. Current configurable model names do not prove immutable model versions. No external write tools or patient messaging introduced. Owner: Security/Privacy accountable data terms; TL responsible integration; PO/CR approve permitted use. Alternative approved hospital-hosted model requires equivalent evaluation. Rejected: assuming compatible HTTP means equivalent safety or retention; claiming legal compliance from encryption. Resolve A01/A04/A09/A13/A16.

## ADR-S0-005 — NFR-010 independent agent deployment

Requirement: PRGD NFR-010 P0290 and §§28.2,29.2/29.4 require independent agent deployment/version/rollback; NFR-002 also references horizontal agent workers. Current protocols/GraphFactory inject services but all execute in API runtime, with shared Settings, request/graph DB context, domain repositories and checkpoint schemas. There is no queue/RPC worker fleet, independent agent image/manifests, per-agent release version, compatibility matrix, service identity or deployment contract tests. Compose service separation does not satisfy this requirement. Current fault isolation is exception handling/checkpoint recovery within a shared API failure boundary. SQLite provider admission constrains multi-host scaling.

Option A — independent workers: extract versioned input/output envelopes carrying actor/encounter/correlation/revision identifiers; authenticate/authorize each service via workload identity; owned queues or RPC with deadlines/backpressure, delivery deduplication and transactional outbox/inbox; lease/retry/DLQ/cancellation policy; independent health, resource limits/autoscaling, release/rollback and per-agent image versions; compatible graph/checkpoint migrations; contract/rolling-version/replay tests; central admission and telemetry. Source evolution and fault drills are prerequisites. Benefits: independent scaling/releases and process failure isolation. Costs: distributed PHI/identity boundary, consistency/duplicate action risk, operational burden and changed latency profile. This is later implementation, not performed here.

Option B — formally amend: retain modular monolith for synthetic Phase 12 release, document process-level agent coupling/versioning and one API worker per container; scale API only after shared admission/checkpoint compatibility tests. Benefits: preserves existing transactional seams and reduces deployment complexity. Costs: coupled rollouts, shared crashes/resources and no independently scaled agents. Future path: stable Protocol/DTO boundaries → durable execution contracts → read-only worker extraction → evaluated generation workers; keep clinical writes deterministic and explicitly authorized. No claim that code modularity equals independent deployment.

Recommendation: **Option B for academic staging only**, contingent on PO/TL/CR written amendment to NFR-010 and affected NFR-002/§§28–29; retain original text and comparison. If production stakeholders require original independent lifecycle, select Option A and block release until implemented/measured. Rejected: silently reinterpret independent deployment; create microservices merely for appearance. Owner TL accountable/responsible architecture; PO/CR/SRE sign-off. Status PROPOSED; A11/A13 remain open.

## ADR-S0-006 — Budgets, isolation and release evidence

Recommendation: approve [budget definitions](docs/stage-0/ACCEPTANCE_BUDGETS.md), [ownership/environment contract](docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md) and [scoring](RELEASE_SCOPE.md) together. These define mandatory measurements rather than assert targets achieved. Source's hospital-operating-hours availability needs a signed operating calendar; no maintenance exclusions until approved. Alternative metrics/thresholds require new contract version before evaluation. Owners: SRE accountable performance/recovery; CR accountable clinical accessibility/UAT; TL responsible evidence; PO approves service expectations. No established approved environment or owners can be inferred from localhost ports. Reject idle records as concurrency, first-token latency as draft completion and mock-only integration as production verification.

## Decision and sign-off ledger

- D01 / ADR-S0-001: two/four roles, care-relationship scope, admin rejection; PO+CR+Security+TL PENDING.
- D02 / ADR-S0-002: approve/finalize/action sequencing, revision binding, rejection/regeneration and cancellation; CR+PO+TL PENDING.
- D03 / ADR-S0-003: release track, provider/region/network/DB/storage/monitoring and named operators; PO+SRE+Security PENDING.
- D04 / ADR-S0-004: approved AI/provider/model/data processing/retention/consent; Privacy+Security+CR+PO PENDING.
- D05 / ADR-S0-005: NFR-010 Option A/B and affected NFR-002 amendment; TL+PO+CR+SRE PENDING.
- D06 / ADR-S0-006: measurement environment/workload/budgets/browser calendar and I/E/P denominators; TL+PO+CR+SRE PENDING.
- D07: shipped extension inclusion, billing exclusion/visibility, full FR-008 event/export scope; PO+CR+TL PENDING.
- D08: named responsible/accountable people and operational authority/isolation; TL+PO+SRE+Security PENDING.

Approved decisions: **none found for this contract version**. Deferred implementations are not approved exceptions. No Stage 1 implementation is authorized by a recommendation in this register.

## S0-RC-2 current disposition — supersedes earlier recommendation defaults

Current D01–D08 choices, responsibilities and external blockers are in [APPROVAL_PACKET.md](docs/stage-0/APPROVAL_PACKET.md) and [decision-register.json](docs/stage-0/decision-register.json). Earlier recommendation paragraphs remain analysis/history and are not approvals.

- D05: retain original production NFR-010/NFR-002; select Option A as mandatory later implementation. Existing monolith is only the preserved intermediate baseline. No academic amendment is adopted to improve completion scores.
- D06: retain original audit weights and 79.75/66.5/42.75 comparison; 37/12/15 groups are coverage inventories, not replacement denominators.
- D01/D02/D07: concrete conservative target policy is ready for owner/domain approval; implementation, PRGD and UI are unchanged. Reproduction of S0-R01 against the approved contract is later isolated verification, not an already demonstrated exploit.
- D03/D04/D08: synthetic local engineering boundary is identified; production account/region/IdP/data terms and named qualified approvers are not fabricated. These remain approval blockers.

The current user delegated Stage 0 engineering work. Such delegation does not turn an AI assistant into a human clinical, security or operational approver. Stage 0 engineering artifacts may validate PASS while the original overall approval gate remains CONDITIONAL. Authorized isolated work and urgent containment have their own applicable permissions/dependencies; a blanket prohibition on every Stage 1 task until every unrelated decision resolves is withdrawn. No Stage 1 mutation is executed by this closeout.

## Recorded owner approval and delegated reference selection

The actual owner response approves the S0-RC-2 synthetic engineering plan and delegates technical defaults. [Approval evidence](docs/stage-0/approval-evidence/project-owner-plan-approval.json) preserves the scope and reviewed content hash. [Production reference architecture](docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md) now selects AWS ap-south-1 and Cognito with private managed/container infrastructure and compatibility/recovery conditions. This supersedes an unselected cloud/identity engineering default; it is not a deployed account or institutional region/data acceptance.

Clinical Reviewer, Security/Privacy and production operator acceptance remain genuine missing inputs. Product-owner approval is recorded only for its actual engineering scope. No later implementation, cloud purchase, real-patient use or clinical sign-off is inferred. The original overall Stage 0 approval gate remains CONDITIONAL until its mandatory signatures and authority are supplied; engineering artifact completion is reported separately.
