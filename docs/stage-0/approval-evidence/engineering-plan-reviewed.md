# Stage 0 decision and approval packet

Contract S0-RC-2, 19 November 2026. Engineering choices below are concrete and reviewable. **No human approval is recorded by preparing this packet.** The user's instruction “do whaever you need to do to complete stage 0” authorizes engineering preparation and routine technical decisions, not impersonation of a clinician, privacy reviewer or production operator.

## What is selected for engineering preparation

Use the preserved product and synthetic local validation boundary; retain all original production requirements, including independently deployable workers; retain original weighted progress scores; preserve every shipped feature and existing source. Proposed clinical/product behavior is explicitly described below and needs genuine approval where indicated. Production release stays blocked.

## D01 - Roles and access

**Disposition:** PENDING_HUMAN_APPROVAL.

Keep Doctor and Administrator as the current product roles; do not invent two new roles. Production clinical-record access requires an assigned active encounter; an appointment alone is not proposed as sufficient clinical-history authority. Clinically relevant history can be read for that authorized patient, while mutation stays scoped to the assigned encounter. Admin operational termination must be distinct from a clinician review decision; clinical proposal acceptance requires the agreed clinician permission. These are target-policy proposals where they differ from source.

**Acceptance authority:** Product Owner; Clinical Reviewer; Security.

## D02 - Review, finalization and actions

**Disposition:** PENDING_HUMAN_APPROVAL.

Keep distinct draft acceptance and clinical finalization. Graph acceptance creates a drafted document; explicit doctor submit/finalize commits reviewed content. A separate explicit action confirmation must bind the finalized document identity, version/content identity and current actor authorization. Edits/rejection/reopen invalidate stale eligibility. Retain default two AI regenerations and the existing configurable 0-10 bound; human rejection/reopen remains uncapped and audited unless a reviewer approves another policy. Graph completion and communication drafts never mean external execution.

**Acceptance authority:** Product Owner; Clinical Reviewer; Security.

## D03 - Deployment target

**Disposition:** PENDING_TARGET_DETAILS.

Immediate engineering validation uses the existing independently owned synthetic local stack on 5565/5566/8086/9266/6366/3006, subject to its ownership/cluster guards. Ultimate release remains production: private TLS edge/BFF/API, database/checkpoint/search/storage/admission boundaries and supervised operational access. No provider account, geographic region, IdP or patient-data production deployment is invented or purchased. Those exact target fields remain a production-contract blocker until supplied.

**Acceptance authority:** Project Owner; production operator; Security.

## D04 - Provider and data boundary

**Disposition:** PENDING_PRODUCTION_DATA_APPROVAL.

For synthetic engineering tests retain the previously exercised Groq OpenAI-compatible adapter and openai/gpt-oss-120b alias, BAAI/bge-small-en-v1.5 embeddings and cross-encoder/ms-marco-MiniLM-L-6-v2 reranker. Record exact model/asset revisions during provisioning; aliases are not immutable revisions. No silent fallback, PHI transfer, live patient messaging or provider-budget bypass. Production provider/region/retention/data-use approval remains required; no paid call is made by Stage 0 closeout.

**Acceptance authority:** Project Owner; Clinical Reviewer; production Security/Privacy.

## D05 - Agent deployment requirement

**Disposition:** SELECTED_ENGINEERING.

Retain original production NFR-010 and affected NFR-002: independently deployable/versioned workers remain mandatory implementation/verification work. Choose Option A for the production target. The current modular monolith remains the preserved engineering baseline, not a waiver or a 100% claim. Do not implement worker extraction during Stage 0.

**Acceptance authority:** Delegated engineering selection; Project Owner confirms release contract.

## D06 - Budgets and scoring

**Disposition:** SELECTED_ENGINEERING.

Retain all original PRGD targets and the ten original weighted I/E/P progress categories. Baseline estimates remain 79.75 / 66.5 / 42.75 with no increase for documentation. The 37 requirement rows, 12 E2E scenarios and 15 production controls are conjunctive coverage/release checklists, not replacement equal-weight score denominators. Approved measurement methods and actual target environment/cost plan are required before benchmarks; no 30-day availability or p95 target is claimed achieved.

**Acceptance authority:** Delegated scoring correction; Project Owner/SRE/Clinical Reviewer approve measurement contract.

## D07 - Shipped scope and audit

**Disposition:** PENDING_HUMAN_APPROVAL.

Retain FR-001 through FR-008, NFR-001 through NFR-017 and all 12 shipped extension groups in traceability. Preserve existing enabled billing/counselling/files/medication features and require correctness/security for anything shipped; do not implement insurance/payment gateways or silently remove features. Require full qualifying-event coverage and authorized audit export. Typed/transcribed input is the engineering baseline; any voice/audio capture obligation requires an explicit product disposition, not a hidden omission.

**Acceptance authority:** Project Owner; Clinical Reviewer.

## D08 - Ownership and authority

**Disposition:** PENDING_NAMED_OWNERS.

The requesting user is the project decision contact, as evidenced by the direct instruction to complete Stage 0; no personal/legal identity or professional qualification is inferred. Codex is the delegated technical preparation/execution assistant, not a human approver. Named clinical reviewer, production operator, security/privacy reviewers and recovery/key custodians remain unassigned unless the user identifies them. Existing shared/protected resources remain unchanged; authorizations are specific to the actual operation.

**Acceptance authority:** Requesting project owner; required deployment/domain reviewers.

## Required responses to finish the original Stage 0 approval gate

1. The project owner confirms or changes the D01/D02/D05/D06/D07 contract choices above for the synthetic engineering track and the retained production target. Approval must identify S0-RC-2 and decision IDs; a general instruction to prepare documents is not clinical approval.
2. Supply the intended production hosting/account boundary, geographic region, IdP, provider/data-use decision and accountable operational contacts for D03/D04/D08, or explicitly leave them unselected. They cannot be invented from the local timezone or Docker deployment.
3. Identify a qualified clinical reviewer and the applicable security/privacy/operations approvers, with approval scope and actual evidence. The project owner may fill multiple ordinary project roles within their actual authority; the agent will not infer clinical qualifications or invent a separate staffed team.

Until these are provided, engineering preparation can finish but **the original full Stage 0 gate remains CONDITIONAL and production BLOCKED**. This is not a new approval policy: the invoked Stage 0 prompt and original RELEASE_SCOPE required these human decisions. No signature hashes or human identity claims are generated by this packet.

## Implementation work that need not wait on unrelated decisions

The original roadmap permits authorized urgent containment and independently owned isolated preparation/fixes while unrelated production decisions remain pending. No task may mutate shared services or execute clinical actions without its applicable authority. This Stage 0 closeout does not itself execute Stage 1; the next request can authorize the specific isolated engineering work with preserved data and failure-regression evidence. Blocking the entire roadmap behind an unselected cloud vendor is not required.

## Approval evidence format

Record decision ID, exact contract version, approving person/project actor, actual role and scope, dated approval source, conditions, and artifact-manifest hash. An assistant-written statement, an unsigned blank form or an automatically changed JSON status is not approval. [release-gates.json](release-gates.json) remains a status index, not an identity/signature authentication system.
