# MediFlow release contract — S0-RC-2

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED. See [approval and governance amendment](docs/stage-0/SOLE_OWNER_APPROVAL.md).


Contract date: 19 November 2026 (Asia/Kolkata). Status: **ENGINEERING BASELINE SELECTED; REQUIRED HUMAN ACCEPTANCE PENDING**. Stage 0 gate: **CONDITIONAL** pending the decisions and assignments below. Production release: **BLOCKED**. This is a reviewable contract candidate, not an approved freeze or permission to process real patient data.

## Authority and version

Implementation baseline is `e9726a6b337feb24e740ef3539d5ceb8163c0637` plus the preserved dirty tree in [baseline-manifest.json](docs/stage-0/baseline-manifest.json). Original branch: `master`; working branch: `codex/stage-0-release-contract`. Source requirements are PRGD v2.0, explicitly marked Draft for Mentor Review, [reference extraction](docs/stage-0/PRGD_EXTRACT.md). No signed approved requirement set was found. Source comments referring to earlier confirmed decisions are historical claims, not new stakeholder signatures.

The Technical Lead (TL), Product Owner (PO) and Clinical Reviewer (CR) must approve this version, its scope, atomic acceptance items and evidence rules before a release denominator is binding. Any subsequent change needs a new version, rationale, affected requirement/test IDs and fresh approvals. Never redefine a requirement or change weights after seeing results. Historical audit percentages remain historical planning estimates.

## Candidate scope and acceptance

All FR-001–FR-008 remain candidate mandatory scope; none is silently waived. [Traceability](REQUIREMENTS_TRACEABILITY.md) records each main flow, acceptance criterion and discrepancy. Each row must pass all its subcriteria, including negative paths, with linked evidence before it counts as implemented. The PRGD's academic/demo scope and future hospital production scope require an explicit release-track choice (ADR-S0-003).

- FR-001: capture/validate typed or transcribed input; flag every approved mandatory field; staff confirmation; persist; block progression on incompleteness. Voice capture itself is unverified and needs a scope decision.
- FR-002: authorized history, encounters, reports, medications/allergies; expandable sources; deny unauthorized retrieval and record denial. Opaque uploads do not prove extracted record retrieval.
- FR-003: approved, versioned corpus; semantic + keyword retrieval, filtering/fusion/reranking and citations; explicit no-relevant-guideline response. The audit's negative retrieval failure must be closed.
- FR-004: SOAP/consultation/referral draft types; visible AI/not-final labels; patient/notes/protocol context; claim-level provenance and confidence/insufficiency presentation. Schema validity alone is insufficient.
- FR-005: inspect sources, edit, approve/reject/regenerate, actor/time/decision audit; approved finalization semantics and bounded regeneration. ADR-S0-002 resolves graph approval versus document finalization.
- FR-006: proposal after approval, explicit human confirmation, deterministic permission/duplicate/availability validation, confirmed result; reject conflicting slot and offer an alternative. No calendar/provider delivery is implied by a local database row.
- FR-007: API and query scoping for every screen/record/action, deny admin clinical approval; resolve two/four roles and broader patient relationship rules under ADR-S0-001.
- FR-008: every qualifying generation/retrieval/tool/review/action/failure event, same-transaction decisions, immutable store, admin filter/query/export, verified complete event inventory.

EXT-001–EXT-012 in the traceability matrix account for shipped extensions and supporting capabilities. Inclusion/visibility in the release is pending PO/CR review. Billing exists but PRGD §32.2 excludes billing: preserve it; decide to include with acceptance or hide via a separately approved implementation change. Do not pretend it is absent or already excluded from deployed UI.

NFR-001–NFR-017 remain recorded, including SSO/MFA, independent deployment, internationalization preparation and recovery. Proposed performance/reliability/browser/accessibility definitions are in [Acceptance budgets](docs/stage-0/ACCEPTANCE_BUDGETS.md). None is measured as achieved here. Production NFRs cannot be waived by calling a local demo production-ready.

Out of scope per PRGD §32: autonomous diagnosis/treatment/prescribing/dosage calculation, patient-facing triage chatbot, insurance claims/payment-gateway integration, native mobile application, multilingual rollout, regulatory certification. Internationalization preparation (NFR-015) remains distinct from multilingual rollout. No permission for external messaging, booking with a hospital system, or real-patient use is granted.

## Definition of Done and evidence rules

A release item needs agreed acceptance, reviewed implementation, current automated verification, real integration/E2E evidence where required, failure/authorization coverage, sanitized retained artifacts tied to exact source/configuration identity, and accountable human sign-off. Generated drafts, communication drafts and proposal decisions never count as external actions. Clinical safety and data-processing approval require qualified reviewers; the agent cannot supply those approvals.

PASS = all specified checks met with evidence; FAIL = tested mandatory criterion failed; BLOCKED = dependency/authorization/evidence prerequisite prevents checking; NOT_RUN = not executed; NOT_APPLICABLE = documented exclusion approved by the gate owner. BLOCKED/NOT_RUN/FAIL contribute zero. NOT_APPLICABLE changes the denominator only through approved justification before scoring; no silent deletion.

## Scoring continuity — S0-RC-2 correction

Retain the original ten weighted I/E/P categories and historical baseline estimates **79.75 / 66.5 / 42.75**. No percentage increases are awarded by documentation or this closeout. The earlier proposed equal-weight 37/12/15 release denominators are superseded, not silently adopted. The 37 requirement rows, 12 scenarios and 15 controls remain conjunctive release-coverage inventories. See [scoring contract](docs/stage-0/SCORING_CONTRACT.md) and its JSON for original weights, formula and acceptance rules.

I: required behavior and invariants implemented/verified. E: every required real-boundary journey verified, including denied/no-evidence/failure paths. P: the actual target satisfies required security, quality, capacity, recovery and operating criteria. A candidate category cannot reach 100 while a mandatory relevant criterion is failed, blocked, not run or missing its genuine approval. Overall release acceptance is conjunctive and is not inferred from a progress percentage.

## Current engineering dispositions

The [approval packet](docs/stage-0/APPROVAL_PACKET.md) and [decision register](docs/stage-0/decision-register.json) contain D01–D08 choices and exact remaining inputs. Current two roles and all shipped features are preserved; distinct draft acceptance/finalization and content-bound explicit actions are the proposed target, not implemented or clinically signed off. Original production NFR-010 independent deployment is retained, not amended away. Immediate validation is synthetic on owned local resources; no real-patient or unapproved external action is permitted. AWS Mumbai/ap-south-1 and Cognito are selected technical defaults. Institutional acceptance of region/IdP/provider data terms and named qualified reviewers remain real external inputs.

Delegated engineering preparation is authorized by the current user instruction. This is not human clinical/security/privacy acceptance. The original full Stage 0 exit remains CONDITIONAL until mandatory approvals are supplied; do not relabel an engineering-only pass as full Stage 0 PASS. Independent authorized isolated work can proceed without waiting for unrelated cloud decisions, preserving the original roadmap's dependency boundaries.

## Release blockers, dependencies and approval

Dependencies: approved scope/role/state decisions, isolated staging, approved provider/model/corpus, clinical review capacity, database/search/storage ownership, hosted CI on release head, synthetic datasets and browser/load/restore facilities.

Inherited audit A01–A16 remain open pending individual disposition and fresh verification. Priority release blockers include A02 knowledge replacement integrity, A03 exposed shared search, A10 attachment deletion integrity, A01/A04 operational AI path, A16 no-match behavior, A11 scope/approval conflict, A13 unverified NFRs and A14 documentation/static-analysis drift. Prior severity is preserved in [ownership ledger](docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md); production blocking does not automatically make every issue P0.

Required full release-contract approvals remain **PENDING**; the actual PO synthetic engineering-plan approval is recorded separately below. Named qualified reviewers remain unassigned. Required scopes: PO scope/roles/extensions; CR clinical states/approval/action safety/UAT/data; TL reproducibility/architecture/quality; Security and Privacy/Legal deployment/provider/data terms; SRE/DBA budgets/isolation/backup/recovery/incident authority. Each signature must record person, verified role, date, contract version/hash, decision IDs, accepted risks, evidence and any expiry. Blank templates, generated text and tool execution do not count as approval. [Decision register](ARCHITECTURE_DECISIONS.md) and [ownership](docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md) are authoritative pending records.

## Recorded owner approval and delegated reference selection

The actual owner response approves the S0-RC-2 synthetic engineering plan and delegates technical defaults. [Approval evidence](docs/stage-0/approval-evidence/project-owner-plan-approval.json) preserves the scope and reviewed content hash. [Production reference architecture](docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md) now selects AWS ap-south-1 and Cognito with private managed/container infrastructure and compatibility/recovery conditions. This supersedes an unselected cloud/identity engineering default; it is not a deployed account or institutional region/data acceptance.

Clinical Reviewer, Security/Privacy and production operator acceptance remain genuine missing inputs. Product-owner approval is recorded only for its actual engineering scope. No later implementation, cloud purchase, real-patient use or clinical sign-off is inferred. The original overall Stage 0 approval gate remains CONDITIONAL until its mandatory signatures and authority are supplied; engineering artifact completion is reported separately.
