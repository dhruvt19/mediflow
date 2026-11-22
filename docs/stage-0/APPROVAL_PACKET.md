# Full Stage 0 approved decisions - S0-RC-4

**Current: S0-RC-4, full Stage 0 PASS under the user's explicit sole-owner final approval.** All seven tasks remain in scope. Prior separate-stakeholder pending language is historical and superseded for this personal project's Stage 0 governance; no independent professional approval is claimed. Production/patient-data use remain BLOCKED.

The [sole-owner final approval](SOLE_OWNER_APPROVAL.md) supersedes separate team-signature assumptions. Full S00.01-S00.07 remains in scope; no engineering-only scope reduction.

## D01 - Roles and access

**APPROVED by the sole owner for the Stage 0 project contract.**

Keep Doctor and Administrator as the current product roles; do not invent two new roles. Production clinical-record access requires an assigned active encounter; an appointment alone is not proposed as sufficient clinical-history authority. Clinically relevant history can be read for that authorized patient, while mutation stays scoped to the assigned encounter. Admin operational termination must be distinct from a clinician review decision; clinical proposal acceptance requires the agreed clinician permission. These are target-policy proposals where they differ from source.

## D02 - Review, finalization and actions

**APPROVED by the sole owner for the Stage 0 project contract.**

Keep distinct draft acceptance and clinical finalization. Graph acceptance creates a drafted document; explicit doctor submit/finalize commits reviewed content. A separate explicit action confirmation must bind the finalized document identity, version/content identity and current actor authorization. Edits/rejection/reopen invalidate stale eligibility. Retain default two AI regenerations and the existing configurable 0-10 bound; human rejection/reopen remains uncapped and audited unless a reviewer approves another policy. Graph completion and communication drafts never mean external execution.

## D03 - Deployment target

**APPROVED by the sole owner for the Stage 0 project contract.**

AWS ap-south-1 reference architecture selected; private ECS/BFF/API, RDS PostgreSQL, compatible private Elasticsearch/Qdrant, S3, KMS/Secrets Manager and central telemetry. No account provisioned, spend approved, actual operator appointed or clinical-data residency accepted. See PRODUCTION_REFERENCE_ARCHITECTURE.md.

## D04 - Provider and data boundary

**APPROVED by the sole owner for the Stage 0 project contract.**

For synthetic engineering tests retain the previously exercised Groq OpenAI-compatible adapter and openai/gpt-oss-120b alias, BAAI/bge-small-en-v1.5 embeddings and cross-encoder/ms-marco-MiniLM-L-6-v2 reranker. Record exact model/asset revisions during provisioning; aliases are not immutable revisions. No silent fallback, PHI transfer, live patient messaging or provider-budget bypass. Production provider/region/retention/data-use approval remains required; no paid call is made by Stage 0 closeout.

## D05 - Agent deployment requirement

**APPROVED by the sole owner for the Stage 0 project contract.**

Retain original production NFR-010 and affected NFR-002: independently deployable/versioned workers remain mandatory implementation/verification work. Choose Option A for the production target. The current modular monolith remains the preserved engineering baseline, not a waiver or a 100% claim. Do not implement worker extraction during Stage 0.

## D06 - Budgets and scoring

**APPROVED by the sole owner for the Stage 0 project contract.**

Retain all original PRGD targets and the ten original weighted I/E/P progress categories. Baseline estimates remain 79.75 / 66.5 / 42.75 with no increase for documentation. The 37 requirement rows, 12 E2E scenarios and 15 production controls are conjunctive coverage/release checklists, not replacement equal-weight score denominators. Approved measurement methods and actual target environment/cost plan are required before benchmarks; no 30-day availability or p95 target is claimed achieved.

## D07 - Shipped scope and audit

**APPROVED by the sole owner for the Stage 0 project contract.**

Retain FR-001 through FR-008, NFR-001 through NFR-017 and all 12 shipped extension groups in traceability. Preserve existing enabled billing/counselling/files/medication features and require correctness/security for anything shipped; do not implement insurance/payment gateways or silently remove features. Require full qualifying-event coverage and authorized audit export. Typed/transcribed input is the engineering baseline; any voice/audio capture obligation requires an explicit product disposition, not a hidden omission.

## D08 - Ownership and authority

**APPROVED by the sole owner for the Stage 0 project contract.**

The requesting user is the project decision contact, as evidenced by the direct instruction to complete Stage 0; no personal/legal identity or professional qualification is inferred. Codex is the delegated technical preparation/execution assistant, not a human approver. Named clinical reviewer, production operator, security/privacy reviewers and recovery/key custodians remain unassigned unless the user identifies them. Existing shared/protected resources remain unchanged; authorizations are specific to the actual operation.

Actual patient-data/production/provider/professional acceptance remains subject to [production conditions](production-conditions.json). Target specifications are not changed product behavior or runtime proof.
