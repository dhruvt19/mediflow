> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 access-control matrix and credential lifecycle

## Operational identities

- **Application/query:** Elasticsearch mediflow_query: read/view-index-metadata on configured mediflow_demo_knowledge, plus monitor for SDK health; writes, unrelated indexes and security administration denied. Qdrant: signed expiring `r` grant for the existing configured mediflow_demo_knowledge collection; point writes and other collections denied.
- **Ingestion:** Elasticsearch mediflow_ingestion: approved index read/write/create/manage on that exact configured index, security and unrelated index operations denied. Qdrant: `rw` on that exact existing collection; point updates succeed, unrelated access and global collection management are denied. Global operator must pre-provision collections; a collection grant does not imply global create/delete privilege. Existing ingestion behavior/data-integrity defects are not waived by authentication.
- **Operator:** server admin/signing secrets only in restricted ignored server files and private maintenance state, separate from backend application configuration. Native snapshots, role provisioning and test collection lifecycle use this trusted local identity. No HTTP reconciliation endpoint exists.
- **Test:** ephemeral Elasticsearch user/role restricted to mediflow_test_*; production corpus denied 403, user/role removed afterward, old credential denied 401. Each Qdrant test grant is limited to a generated mediflow_test_UUID; separate trusted operator provisions/removes that test collection. The grants expire after one hour; deletion of their collection is not claimed to cryptographically revoke an unexpired JWT.

## Evidence and integration

[Actual source permission tests](../identity-write-verification.json): query writes 403; ingestion ES write 201 and Qdrant write 200; unrelated/global operations 403. Only generated synthetic sentinel records were used, then removed; original document/vector/payload hashes unchanged. [35 actual runtime checks](../live-verification.json) include actual RagRuntime SDK health/retrieval/count and invalid/anonymous/unrelated/admin denials. [Connected integration](../connected-rag-result.json) used the real authenticated original services and disposable test resources; HashEmbeddingService/FakeLlmClient are explicitly synthetic. [Other-context denial](../network-context-verification.json) gives Docker-bridge 401 evidence.

RagRuntime now routes ingestion through separate clients; strict identity mode is enabled in the actual backend environment and declared disposable profile. Legacy development fallback remains available only where strict mode is not selected; production must select strict mode and its release gates. Configuration checks reject missing/shared identities in strict mode. Qdrant keys/ingestion passwords are hidden in Settings repr; startup logs no longer print service URLs. Health classifies 401/403 as unauthorized without returning vendor payloads. Query and ingestion clients are all closed by lifecycle cleanup.

## Credential rollout and transport

New server secrets were created without overwriting the only old credential file, ACL-restricted to owner/SYSTEM. Actual clients were migrated only after replacement authentication worked. The original corpus configuration was preserved: an initial default-corpus permission mistake was detected by a real client check and corrected to mediflow_demo_knowledge. Actual quota/provider/database configuration remained unchanged. Current backend .env is also owner/SYSTEM restricted. No provider key, HMAC key or DB password was rotated to obtain passing tests.

Current application Qdrant grants expire seven days after issue; owner must renew bounded grants before expiry and reload/reverify clients in an approved window. Server signing-key rotation invalidates grants and requires coordinated client replacement; no automatic revocation claim. Local test HTTP is limited to approved loopback/private-Docker personal-project context; remote/shared use requires TLS and separate institutional controls. This is not a production TLS deployment.

The stopped disposable Stage 4 profile now requires scoped Qdrant/query/ingestion secrets and operator collection provisioning. New init can generate them; an old five-key secret file must be migrated non-destructively under its resource-ownership guards. Never delete that old file or populated volumes to run init again. Its full re-provisioning was NOT_RUN here. [Qdrant security capabilities](https://qdrant.tech/documentation/security/) support JWT scopes; actual 1.19.1 denied global collection creation with a scoped grant, which the fixtures now respect.
