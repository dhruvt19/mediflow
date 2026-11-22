> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 original provider uncertainty and reconciliation

## Original store and observed capacity

The configured backend uses a single-host SQLite traffic store, HMAC-bound to the existing secret; not Redis, not a provider token/money ledger and not a multi-host quota backend. [Original sanitized inventory](../original-quota-inventory.json), [operator status](../original-operator-status.json), [exact admission classification](../original-admission-classification.json) retain the actual evidence.

Three original leases are expired and uncertain; all three belong to the original operator identity. Provider global limit is 4 and operator per-user limit 3: three reserved globally, zero free for that operator, nominally one global slot for another legitimately eligible existing actor. Do not describe global capacity as entirely exhausted or create a new actor/namespace to evade the operator restriction. Daily call credits remain nonrefundable; no counters or leases were cleared, no quota secret changed and no replacement store used. The original source bytes match the pre-maintenance hash.

## Evidence classification and actions

Every listed original lease remains **UNKNOWN / NOT ELIGIBLE FOR RELEASE**. Expiry is not terminal provider evidence. The original schema has no provider request reference, and the available local audit/store records do not supply reliable per-request provider completion/cancellation evidence. No provider billing/status response was invented or inferred from age. There was no authorized terminal candidate, so no live reconciliation was performed and no live provider smoke call was sent. Synthetic isolated stores/test transport are never credited as restored original-provider service.

The sole owner must obtain authoritative provider request/usage/terminal evidence matched to each original lease, or separately approve a rigorously defined uncertainty-handling accounting policy consistent with the original safety contract. A general maintenance approval does not release these leases. No request to create a new quota namespace is part of this handoff.

## Hardened original operator pathway

The existing app.usage_controls command is retained, not replaced by an HTTP API. Reconcile now requires explicit terminal confirmation, evidence file/checksum and provider reference/outcome, operator identity, exact expected original store and a new private consistent pre-change backup. Approved terminal outcomes: completed, failed, cancelled or not_executed. Evidence content/lease binding and store path must match; JSON alone is an operator assertion, not provider truth. Preserve the underlying independently verified provider record privately.

The SQLite transaction archives original lease fields and evidence/outcome/HMAC references before removing only the active reservation. It never refunds/prunes counters during reconciliation. Same proof is idempotent, conflicting proof fails, active/unknown leases are refused, concurrent attempts produce one accounting effect. The optional audit table is created only by that explicit authorized operation; no live schema change occurred. Status/readiness now inspect read-only rather than pruning historical counters.

The original status CLI was run successfully without changing the store. Core and CLI tests use independent temporary databases with fake provider responses, including evidence rejection, atomic archive, concurrency, wrong-store refusal, consistent backup, restart and duplicate protection. Live original reconciliation and normal original operator/provider execution remain **BLOCKED**, not passed.

## Readiness

Actual application startup/liveness works. Original /ready returns 503 usage_controls_unavailable while the three uncertain reservations remain, instead of a false green. The [restored-copy database outage test](../application-recovery-outage.json) distinguishes database_unavailable during outage from quota uncertainty after database reconnection; liveness remains 200. No clinical/LLM/RAG whole-project success is inferred.
