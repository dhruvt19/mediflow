# Problem statement and objectives

## Academic problem statement

How can a healthcare documentation application combine structured patient records and a versioned knowledge corpus to produce useful draft documentation while preserving source attribution, access boundaries, durable human review, and deliberate execution of subsequent work?

The technical problem is broader than text generation. Patient context must be scoped to the caller; retrieved passages must remain identifiable; malformed or unsupported model output must be rejected or marked insufficient; decisions must survive process interruption; duplicate requests must not create duplicate actions; concurrent edits and payments must preserve invariants. A workflow that solves only generation leaves these integration problems unresolved.

## Primary objectives

1. Maintain structured patients, encounters, intake records, appointments and clinical documents with role and assignment checks.
2. Build a bounded evidence package from authorized records and controlled knowledge sources.
3. Produce schema-validated drafts and proposals with deterministic evidence checks.
4. Pause for review and retain recoverable workflow state and document revisions.
5. Require explicit authorization for local follow-up appointment, task, and unsent communication-draft creation.
6. Preserve traceability through idempotency, audit events, concurrency guards, and reproducible evaluation artifacts.

## Secondary and non-functional objectives

Provide role-aware screens; support resumable intake; retain medication/counselling/file/billing history; expose typed errors and bounded transport; fail clearly on unavailable dependencies; bound model calls, input sizes and retries; separate secrets and private storage from source. These objectives are implemented to different degrees and do not imply a service-level guarantee.

Performance targets, multi-host resilience, production identity federation, and clinical usefulness require separate acceptance evidence. Future research can compare retrieval strategies, quantify evidence faithfulness and insufficiency detection, and study clinician editing burden. These are proposed studies rather than reported outcomes.

Evidence: `backend/app/core/config.py`, `backend/app/core/traffic.py`, `backend/app/services/idempotency_service.py`, `backend/app/evaluation/`, and the service modules indexed in section 12.
