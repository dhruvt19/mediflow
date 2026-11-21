> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 engineering handoff and release gate

## 1. Executive summary

**Stage 1 exit: BLOCKED.** Approved Docker exposure/authentication maintenance is deployed and verified; original data and quota state are preserved. The original operator AI path still has three unproven terminal outcomes, so no capacity was released and real-provider admission is not falsely marked restored. The actual application starts; readiness accurately stays 503 for protected quota uncertainty.

## 2. Baseline and environment

Personal laptop, sole owner/developer confirmed in chat. Branch codex/stage-1-security-and-admission; HEAD e9726a6b337feb24e740ef3539d5ceb8163c0637 plus preserved dirty work. Eight hundred fifty-eight Git-visible files and binary diffs privately preserved before edits; original container configs and relevant ignored client/server secret references protected separately. Source changes are minimal Stage 1 auth/quota/operator/test/configuration work. Stage 0 S0-RC-4 prerequisite passed before modifications. Protected 5543 and original configured app DB 5545 were not restarted. No production, clinical use, commit/push or paid provider request.

## 3. Stage 1 task status

- **S01.01 CONDITIONAL:** runtime/persistence/ownership inventoried; eight PostgreSQL dataset restores, three Qdrant restores and actual Elasticsearch security/global-state native restore verified; rollback/prechange evidence retained. Sonar cold data retained, but complete restored-project/owner-login proof unavailable. Native Windows PG remains separately protected.
- **S01.02 CONDITIONAL:** named Docker services now private/loopback and search/vector/Sonar protected APIs deny anonymous access; legitimate data clients work, including other-context denials. Native Windows PG 5432 remains wildcard-bound, authenticated, outside approved Docker mutation scope; full host perimeter not certified.
- **S01.03 PASS for the approved local target:** distinct exact-corpus query/ingestion/operator/test identities operational; write/denial/source-data hashes verified, temporary test ES credentials revoked. Future remote TLS and old stopped profile secret migration remain separate documented conditions.
- **S01.04 PASS for available evidence:** all three original leases inspected and retained UNKNOWN; TTL not treated as provider evidence. Missing provider correlation/terminal records are documented, not invented.
- **S01.05 BLOCKED:** original status and read-only readiness verified; hardened transactional/evidence-bound original operator command and tests complete. No eligible original lease or live provider proof; operator has zero free slots. No namespace/quota bypass.
- **S01.06 CONDITIONAL:** six approved service restarts/data/auth checks and actual app startup/graceful shutdown pass. Restored-copy DB outage/reconnection and quota uncertainty are accurately distinguished. Sonar owner-login/functionality and broader host boundaries remain unverified; no original 5545 outage was injected.

## 4. Files changed

Exact per-file purpose/impact/security/test linkage in FILE_CHANGES.json. Changed traffic/evidence-bound original CLI; typed search credentials/strict separation and authenticated runtime/client lifecycle; health error classification; local Compose authentication/private publishing; disposable-stack scoped provisioning/test fixtures; offline guards, deterministic tests, configuration example and operational documentation. Relevant ignored environment/secret files were changed only as approved and retained privately. Prior unrelated dirty frontend/observability/workflow changes were preserved, not attributed to Stage 1.

## 5. Infrastructure changes

[Inventory](../STAGE_1_INFRASTRUCTURE_INVENTORY.md), [recovery](../STAGE_1_BACKUP_RECOVERY_REPORT.md), [identity matrix](../STAGE_1_ACCESS_CONTROL_MATRIX.md). Before: anonymous ES/Qdrant 200 and wildcard publishing. After: authentication denial 401, exact target grants, local binds/private main DB, same named data volumes. Sonar forced auth true; protected APIs 401, public status remains 200. All original selected containers retained stopped; no volume/index reset. Windows firewall rules and native PostgreSQL service were not changed. Reviewed maintenance approval is retained in docs/stage-1/approval-evidence; no additional fictional stakeholder approvals.

## 6. AI admission findings

[Original evidence and mechanism](../STAGE_1_PROVIDER_RECONCILIATION.md). Three expired uncertain operator leases; total 3/4 globally reserved, operator 3/3. One nominal global slot for another legitimately eligible actor does not restore the original saturated operator path. No terminal provider request linkage was found in the original schema/available local records. Original counters/HMAC/store/provider configuration remain intact. No original lease reconciliation or real-provider invocation was performed.

## 7. Tests

[Detailed report](../STAGE_1_TEST_REPORT.md): 1,379 offline tests plus 14 guards; five authenticated real-backend RAG tests with explicit fake embedding/LLM scope; three operator tool unittests; 35 live checks, six source write/denial tests, native recoveries, six service restarts, actual app startup and recovered-copy DB outage. Final exact checks and hashes in validation-results.json. Initial failed setup/provisioning/test-scope attempts are retained with corrections. No skipped/deselected/mocked/live-boundary result is misclassified.

## 8. Critical remaining risks

**P1:** unknown original provider outcomes block safe operator admission restoration; conservative readiness remains degraded. Native Windows PG wildcard listener needs its own network/ownership review beyond Docker containment. Sonar operator credential/functionality is unverified, though protection/data volumes/cold backup/restart are verified. Inherited ingestion/file/action-version defects remain for later stages.

**P2:** seven-day application Qdrant grants need controlled renewal; old five-key disposable secrets need explicit migration before use; HTTP is only approved for this local/private personal-project context; remote TLS/secret-vault and production operations remain unverified. No newly reproduced P0 exploit or proof of absence of vulnerabilities. No clinical compliance certification.

## 9. I/E/P assessment

I: partial Stage 1, code and deployed containment verified but original admission restoration incomplete. E: partial, real search/vector/recovery and denial evidence exists; normal original provider workflow and broader browser proof remain absent. P: blocked, local maintenance is not production readiness. Original weighted historical estimates remain 79.75% / 66.5% / 42.75% as reference; current totals were not recalculated or increased for documentation. Stage 0 original weights/requirements are unchanged.

## 10. Exit decision

BLOCKED on S01.05 and the explicit residual boundaries above. The requested safe classification is complete, but an incomplete mandatory admission criterion is not PASS. General owner maintenance approval is not fabricated provider terminal evidence. Do not clear leases, refund counters, rotate HMAC, disable controls or move namespaces to turn readiness green.

## 11. Next-stage readiness

Resolve original-provider terminal evidence (or a separately reviewed, explicit uncertainty policy) before claiming original AI admission restored. Obtain/verify the owner's existing Sonar operator credential and decide the separate native Windows PG network scope. Stage 2 independent code/data-integrity preparation can follow the original roadmap dependency rules using owned synthetic resources; do not treat this blocked Stage 1 as a full exit. Reproduce tests via the documented safe offline/guarded commands; never plain DB pytest against 5543. No Stage 2 implementation is included in this task.
