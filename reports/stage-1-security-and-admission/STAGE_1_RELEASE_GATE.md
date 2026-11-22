# Stage 1 release gate — PASS

All six Stage 1 tasks pass for the approved sole-owner personal-laptop environment. Stage 0 S0-RC-4 was verified before Stage 1 changes. This closes the full local Stage 1 contract; it does not certify production deployment, clinical use, all shipped workflows or 100% project completion. See [machine-readable gate](release-gates.json).

## Completed tasks and evidence

- **S01.01 — PASS:** complete pre-existing work preserved; owned resources identified; seven PostgreSQL datasets and the actual configured 27-table application dataset independently restored, three Qdrant snapshots restored, original Elasticsearch native snapshot including security/global state restored, and [SonarQube cold-data restore](sonar-functional-restore.json) recovered the existing project and working administrator access.
- **S01.02 — PASS:** six maintained Docker services use loopback/private-network access and protected APIs deny anonymous/invalid clients. [Other-network-context probes](network-context-verification.json) deny access. The separate native Windows PostgreSQL listener was investigated: [its existing HBA rules reject non-loopback access](native-postgres-network-check.json). No native service/configuration/firewall change was required.
- **S01.03 — PASS:** actual query and ingestion identities are separate and limited to the original configured corpus. Authorized writes/queries work; query writes, unrelated resources and global administration fail. Test resources have disposable scoped credentials. [Access matrix](STAGE_1_ACCESS_CONTROL_MATRIX.md).
- **S01.04 — PASS:** all three original uncertain provider reservations were investigated and remain UNKNOWN. No terminal proof was invented; none is eligible for release. [Provider accounting report](STAGE_1_PROVIDER_RECONCILIATION.md).
- **S01.05 — PASS:** the original guarded operator status/reconciliation mechanism was verified; evidence-bound release/backup/archive/idempotence were tested on isolated stores. No original lease was eligible, so live reconciliation was correctly not executed. One existing original doctor account authenticated through the original login/JWT middleware and completed [one real synthetic provider request](authenticated-live-provider.json) through the original adapter, real HTTPS transport and original durable quota store, within unchanged global/user limits. The temporary verification route is not a shipped clinical workflow. No new account, quota namespace, store, HMAC key or higher limit was used.
- **S01.06 — PASS:** maintained services restarted with retained data/access controls. Original application startup and graceful shutdown, restored-copy DB outage/reconnection and accurate degraded readiness were exercised. [Sonar operator recovery](sonar-operator-recovery.json) preserved original project metadata, authenticated project-scoped scanner access and credentials across another restart. [Test report](STAGE_1_TEST_REPORT.md).

## What remains deliberately degraded

Three legacy reservations still consume 3/4 global slots and all 3/3 slots for the CLI operator actor. The existing authenticated application actor used the one available global slot and released only its own successful new request. Provider credits increased by one globally and one for that existing user. The pre-call store is backed up; no credit refund or unknown reservation release occurred. Normal admission may prune expired historical counters; status/readiness remain read-only. Store bytes therefore legitimately differ from the earlier pre-call baseline.

`/ready` still returns **503 usage_controls_unavailable**, accurately reporting retained uncertainty. Stage 1 explicitly requires conservative accounting and truthful readiness; it does not require unsafe release of UNKNOWN requests to make readiness green. Obtain authoritative per-request provider terminal evidence before using the original guarded CLI to release any eligible legacy reservation. This residual condition is not resolved by Stage 1 PASS.

## Correction of the initial assessment

The [initial blocked assessment](history/initial-STAGE_1_RELEASE_GATE.md) and [initial gate](history/initial-release-gates.json) are retained. It conflated the CLI operator's full actor bucket with all authenticated application admission, treated a native PostgreSQL wildcard listener as exposure without completing the HBA check, and lacked Sonar administrator/functional restore proof. New direct evidence closes those findings. No acceptance requirement, quota policy or score weight was relaxed.

## Verification and remaining project scope

Backend offline: 1,379 passed, one DB-only deselected; 14 separate acceptance guards; five connected RAG tests with explicitly synthetic embeddings/LLM; three operator provisioning tests; 35 original-service runtime checks and six write/denial checks. The separate real-provider proof is one synthetic request, not the five mocked RAG cases. No coverage percentage or whole-project correctness claim is inferred.

Historical project estimates remain 79.75% implementation / 66.5% verification / 42.75% production readiness; no new whole-project score is awarded. Later-stage data integrity, workflow/action safety, complete browser/clinical verification, performance, production TLS/secrets/identity, supported Sonar database, multi-host quota architecture and operational recovery remain subject to their roadmap gates. Seven-day Qdrant grants and Sonar scanner token require renewal before expiry.

Proceed to Stage 2 under the original roadmap dependencies and protected-resource boundaries. Production/clinical deployment remains **BLOCKED**. Protected PostgreSQL 5543 and unrelated services were not changed or restarted.
