# Stage 1 verification report

## Executed checks

- Stage 0 full sole-owner gate: PASS before Stage 1 edits, retained in [prerequisite evidence](stage0-prerequisite.json). Its frozen source hashes remain historical baseline hashes; authorized Stage 1 changes are separately recorded, not hidden by replacing that baseline.
- Backend offline runner: **1,379 passed, one explicitly DB-only deselected, 18 warnings**; separate acceptance guards **14 passed, two warnings**. Exact command: `.\backend\.venv\Scripts\python.exe backend/run_offline_tests.py --junitxml=../audit/stage-1/offline-release.xml`. DB URLs point to unused port 9; external transport guards and model/provider-off settings remain enforced. New search secrets/strict mode are explicitly cleared for offline isolation. Deselected is not passed.
- Connected real-service RAG: **5 passed**, using disposable namespaces and authenticated original Elasticsearch/Qdrant, HashEmbeddingService/FakeLlmClient; no live provider. Command/env scope and credential revocation in [connected result](connected-rag-result.json); raw logs/JUnit remain local ignored evidence.
- Operator vector provisioning: **3 unittest cases passed**, existing collections preserved, missing collection created only with operator key, mismatched config refused without replacement. Public standard-library JWT issuer interoperated with actual Qdrant: permitted collection 200/unrelated 403.
- Native recovery: seven initial PostgreSQL datasets plus the actual configured 27-table application dataset restored; three Qdrant snapshots restored; actual original Elasticsearch native snapshot including security/global state restored independently with unchanged document hashes and restored user permissions.
- [Live SDK/access checks](live-verification.json): 35 passed, correct actual demo corpus, original quota unchanged. [Write/denial checks](identity-write-verification.json): six passed; sentinels removed and original data hashes unchanged. [Other-context probes](network-context-verification.json): three independent Docker-bridge protected-service 401s.
- [Six maintained-service restarts](restart-verification.json): data fingerprints/volumes and authorization preserved; 5543 not restarted. Actual application starts/gracefully shuts down against its original 5545 DB; on a separately restored copy, stopping DB gives 503 database_unavailable and liveness 200, restart reconnects and returns 503 quota uncertainty. Original quota unchanged throughout.
- Canonical backend-CWD Ruff lint/format, Git whitespace, scoped known-secret checks and source-change allowlist results are retained in validation-results.json after final packaging checks.

No test counts are summed as unique coverage. No code coverage percentage collected. Raw protected data/backups/secrets are not in public artifacts.

## Failed attempts and corrections

Initial Qdrant snapshot restore used a path outside its permitted snapshot directory: rejected, then corrected and three restores passed. Initial scoped test clients could not globally create Qdrant collections: four setup errors, then operator pre-provisioning was separated from exact-collection test grants; all five integration tests passed. Initial source credentials targeted the default rather than configured demo corpus: real client 403 caught it; grants corrected without changing source corpus names/data.

The Docker main DB loopback bind hit native Windows PostgreSQL 5432: failed unstarted replacement was removed without deleting volumes, main Docker DB was retained privately on its original network. A first outage harness stopped the named legacy 5434 DB, which correctly did not affect the configured 5545 application connection; it was restored, and that test assumption was corrected. The first copied-DB fixture used tmpfs/dynamic publishing unsuitable for restart persistence, was retired, and was replaced by an owned named volume/fixed mapping. The final restored-copy outage/reconnection passed. These fixture/scope failures are retained, not reclassified as original application defects. Initial Ruff formatting findings were corrected; final scoped checks passed.

## Not executed / remaining scope

Original unknown lease release (no eligible evidence), real shipped browser/clinical workflows, remote/shared TLS rollout, hosted CI, production load/RPO/RTO/WCAG, and native Windows PG reconfiguration (unnecessary after HBA/network-denial verification). The full CLI operator actor remains 3/3; normal authenticated application admission passed separately. No ordinary pytest or migration ran against 5543. Stopped old-profile Stage 4 secret migration/full re-provisioning was not executed. The five connected RAG tests use fake LLM/hash embeddings. The additional one-request authenticated provider check uses the real provider and original settings/store; it is not a whole shipped-workflow or clinical validation.

## Completion verification

- [One real authenticated provider request](authenticated-live-provider.json): 200, real HTTPS response/reference and model/token usage; missing/invalid JWT 401 with no dispatch; at most 4/4 global and 1/3 existing-user reservations, old three unchanged, one legitimate provider credit each, no quota configuration/key/store/limit change. Temporary integration-probe route, not a shipped clinical workflow.
- [Native PostgreSQL boundary](native-postgres-network-check.json): actual HBA loopback-only SCRAM rules, non-loopback connection explicitly rejected, configuration unchanged.
- [Sonar independent restore](sonar-functional-restore.json) and [operator recovery/restart](sonar-operator-recovery.json): existing project and metadata preserved, strong recovered operator authentication works, anonymous protected API 401, default password invalid, project-scoped scanner token can read quality gate but cannot administer users. Scanner PowerShell parser and actual authenticated endpoint checks cover the script change. Existing quality-gate verdict is recorded, not changed to force Stage 1 PASS.
- First Sonar Windows bind-mount fixture encountered disk watermarks; stopped/retained and repeated with a dedicated named volume. No weakened security/disk thresholds.

Earlier zero-provider-call and byte-identical quota records are historical evidence before the new authorized provider call. Current artifact/allowlist/known-secret/ZIP checks are in [validation results](validation-results.json).
