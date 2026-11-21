# Stage 1 provider accounting and normal admission — PASS

## Original state and investigation

The original configured traffic store is single-host SQLite with its original HMAC key and limits. [Original inventory](original-quota-inventory.json) and [read-only CLI status](original-operator-status.json) document three expired, uncertain reservations, all under the CLI operator identity. The original schema has no provider request reference. Historical provider timeout/interruption records do not prove terminal completion/cancellation. All three remain **UNKNOWN, ineligible for release**; TTL and general maintenance approval are insufficient evidence.

Global concurrency is 4 and actor concurrency 3. The operator bucket remains full at 3/3; globally one slot was available to a legitimately eligible existing authenticated actor. No new account/namespace/store was created to obtain capacity. The original three full lease rows remained unchanged before, during and after the real-provider check.

## Evidence-bound original operator mechanism

The existing `python -m app.usage_controls` CLI is retained. Reconcile requires terminal confirmation, a lease-bound evidence file with SHA-256/provider reference/outcome, an operator identity, the exact expected original store and a new consistent private pre-change backup. Underlying independently verified provider evidence must be retained privately: operator JSON alone is not provider truth.

Only completed/failed/cancelled/not_executed terminal outcomes are accepted. The same SQLite transaction archives original lease fields and evidence/HMAC references before removing that eligible active reservation. No counter refund/pruning occurs during reconciliation. Repeated identical proof is idempotent; conflicting proof and active/unknown leases fail closed; concurrency produces one effect. Status/readiness are read-only. Automated tests exercised the CLI, backup, archive, concurrent reconciliation, malformed evidence and exact-store refusal on isolated fixtures. Original status succeeded without changing source bytes. Live reconciliation count is **zero**, because eligible original leases count is **zero**. The optional audit table was not added to the original store by a fictitious release.

## Actual authenticated provider proof

[One real synthetic call](authenticated-live-provider.json) used an already-existing recovery doctor account. Original login, JWT dependency, middleware, configured database 5545, provider factory, real HTTPS transport and the original durable store were used. A verification-only temporary route reached the admission seam; no shipped product route was modified. Missing/invalid tokens returned 401 and did not dispatch a provider request. Valid authentication returned 200 with nonempty provider output, an actual provider request reference and reported model/token usage.

At dispatch: global reservations 4/4, existing-user reservations 1/3, original three reservations unchanged. On successful completion only the new request reservation ended; the three legacy reservations remain. Legitimate provider credits increased by one globally and one for the existing user. No unexpired prior counter decreased. The pre-call store/history is privately backed up; ordinary request accounting pruned expired historical counters. Original quota configuration/key/store/limits were unchanged, but store bytes legitimately changed due to normal accounting. Earlier byte-identity statements describe the period before this authorized call.

The adapter's default latency value was not a measured response time; no latency budget is claimed. This proves one controlled integration request, not clinical output quality, an entire shipped workflow, every model or all AI functions.

## Readiness and follow-up

`/ready` correctly remains 503 usage_controls_unavailable while old uncertainty persists. [Restored-copy outage evidence](application-recovery-outage.json) separately shows database_unavailable during outage and usage_controls_unavailable after reconnection, with liveness 200. Do not disable controls, reset state, rotate HMAC, create identities or raise limits to turn readiness green. Obtain reliable provider terminal evidence before any future original CLI reconciliation. Existing project defects and production deployment remain outside this Stage 1 admission proof.
