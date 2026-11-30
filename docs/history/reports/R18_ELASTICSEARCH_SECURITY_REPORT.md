# R18 — Elasticsearch authentication and Compose credentials

Date: 18 November 2026. Dedicated Stage 4 local stack security: PASS. Shared/default-stack rollout: BLOCKED (maintenance authorization and existing client credential migration not performed).

## Ownership and boundary

Read-only Docker inventory confirmed Elasticsearch 8.19.3 at existing `mediflow-elasticsearch`, Compose project `mediflow`, port 9200 on all interfaces, with persistent storage. Qdrant is 1.19.1. The earlier R4 ownership artifact was retained. These instances also serve existing work; they were not restarted, recreated, credential-rotated or reindexed. Source Compose changes do not change a running container.

All executable security validation used `compose.stage4.yml`, project `mediflow-stage4-verified`, a new labelled Elasticsearch container, a new named search volume, and loopback port 9266. It cannot attach the default project's index volume. The API uses its project-local Elasticsearch service. No mapping change was made to an existing index.

## Implemented configuration

Default `docker-compose.yml` now enables Elasticsearch security, restricts host bindings to loopback, requires PostgreSQL password injection and reads the Elasticsearch bootstrap secret from ignored `secrets/elasticsearch.env`. The actual default bootstrap file is not generated or applied to existing shared storage automatically. Root/backend environment examples contain placeholders; `secrets/` is ignored.

The dedicated stack provisions generated secrets via its ignored env file. `scripts/stage4_ops.py infra` creates an application role/user using authenticated security APIs. The app has cluster `monitor` (required by the client's health/ping) and read/write/create/manage permissions on only `mediflow_knowledge`. It has no security-administration or unrelated-index privileges. Index `manage` supports the existing repository's explicit ingestion/reset operations; use a separate ingestion identity if deploying a read-only query API.

`backend/app/rag/runtime.py` authenticates the shared production client factory. RAG integration utilities use the same username/password variables, including negative backend tests. Those clients retain normal TLS certificate verification; they do not add a verification bypass. Settings reject half-configured credential pairs. The app does not use the `elastic` bootstrap superuser.

## Executed validation

- Initial cold-node provisioning timed out; evidence is retained in `infra.log`. A subsequent empty-cluster-role attempt failed the application root/ping check. Adding the required read-only cluster monitor privilege resolved it; `infra-final.log` records successful provisioning.
- Anonymous GET: 401. Invalid application credentials: 401. Valid application credentials: 200.
- Application access to security administration: 403. Create an unrelated index: 403.
- Five real authenticated Qdrant/Elasticsearch integration tests passed with no skips, using HashEmbeddingService and FakeLlmClient. A temporary identity limited to `mediflow_test_*` was removed in `finally`; the application role was not widened.
- Actual `RagRuntime` / `ElasticsearchRepository`: initialized the dedicated index, passed health, and counted it successfully from inside the API container.
- A synthetic document was written, only the dedicated search container was restarted, and the same document was retrieved afterward. Anonymous and bad credentials were rejected again. See `runtime.json` for final execution status.
- Exact scan of real local and generated credentials across tracked/untracked non-ignored candidate files: zero matches. No private env contents appear in reports.

## Remaining shared rollout and rollback plan

A read-only final request to the existing service at 9200 returned anonymous HTTP 200. It remains an operational risk until a reviewed maintenance window. Do not treat the new disposable proof as evidence that 9200 rejects anonymous access. The operator must identify every current client, retain the existing Compose config and volume identity, take and verify an index snapshot/backup, provision secrets outside Git, create the scoped application role, update each approved client, and recreate only the owned Elasticsearch service using the same named volume. Verify anonymous=401, authenticated success and pre/post index fingerprints before declaring closure. Preserve the backup and old configuration. Rollback must retain the data volume and follow the approved security policy; disabling authentication on an exposed interface is not an acceptable production recovery step. This shared rollout/rollback procedure is NOT TESTED and requires separate authorization.

HTTP TLS is disabled only for the loopback/local disposable boundary. Remote or shared-network operation requires TLS and managed secret distribution. Qdrant and SonarQube on the pre-existing all-interface bindings remain outside this safe rollout; no shared service was changed.

Configuration/privilege references: [Elastic 8.19 Docker installation](https://www.elastic.co/guide/en/elasticsearch/reference/8.19/docker.html), [security privileges](https://www.elastic.co/guide/en/elasticsearch/reference/8.19/security-privileges.html), [built-in user guidance](https://www.elastic.co/guide/en/elasticsearch/reference/8.19/built-in-users.html).
