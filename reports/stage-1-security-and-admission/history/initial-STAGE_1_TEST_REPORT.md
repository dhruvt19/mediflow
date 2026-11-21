> HISTORICAL INITIAL ASSESSMENT: superseded by the current Stage 1 release gate after additional runtime evidence.

# Stage 1 verification report

## Executed checks

- Stage 0 full sole-owner gate: PASS before Stage 1 edits, retained in [prerequisite evidence](../stage0-prerequisite.json). Its frozen source hashes remain historical baseline hashes; authorized Stage 1 changes are separately recorded, not hidden by replacing that baseline.
- Backend offline runner: **1,379 passed, one explicitly DB-only deselected, 18 warnings**; separate acceptance guards **14 passed, two warnings**. Exact command: `.\backend\.venv\Scripts\python.exe backend/run_offline_tests.py --junitxml=../audit/stage-1/offline-release.xml`. DB URLs point to unused port 9; external transport guards and model/provider-off settings remain enforced. New search secrets/strict mode are explicitly cleared for offline isolation. Deselected is not passed.
- Connected real-service RAG: **5 passed**, using disposable namespaces and authenticated original Elasticsearch/Qdrant, HashEmbeddingService/FakeLlmClient; no live provider. Command/env scope and credential revocation in [connected result](../connected-rag-result.json); raw logs/JUnit remain local ignored evidence.
- Operator vector provisioning: **3 unittest cases passed**, existing collections preserved, missing collection created only with operator key, mismatched config refused without replacement. Public standard-library JWT issuer interoperated with actual Qdrant: permitted collection 200/unrelated 403.
- Native recovery: seven initial PostgreSQL datasets plus the actual configured 27-table application dataset restored; three Qdrant snapshots restored; actual original Elasticsearch native snapshot including security/global state restored independently with unchanged document hashes and restored user permissions.
- [Live SDK/access checks](../live-verification.json): 35 passed, correct actual demo corpus, original quota unchanged. [Write/denial checks](../identity-write-verification.json): six passed; sentinels removed and original data hashes unchanged. [Other-context probes](../network-context-verification.json): three independent Docker-bridge protected-service 401s.
- [Six maintained-service restarts](../restart-verification.json): data fingerprints/volumes and authorization preserved; 5543 not restarted. Actual application starts/gracefully shuts down against its original 5545 DB; on a separately restored copy, stopping DB gives 503 database_unavailable and liveness 200, restart reconnects and returns 503 quota uncertainty. Original quota unchanged throughout.
- Canonical backend-CWD Ruff lint/format, Git whitespace, scoped known-secret checks and source-change allowlist results are retained in validation-results.json after final packaging checks.

No test counts are summed as unique coverage. No code coverage percentage collected. Raw protected data/backups/secrets are not in public artifacts.

## Failed attempts and corrections

Initial Qdrant snapshot restore used a path outside its permitted snapshot directory: rejected, then corrected and three restores passed. Initial scoped test clients could not globally create Qdrant collections: four setup errors, then operator pre-provisioning was separated from exact-collection test grants; all five integration tests passed. Initial source credentials targeted the default rather than configured demo corpus: real client 403 caught it; grants corrected without changing source corpus names/data.

The Docker main DB loopback bind hit native Windows PostgreSQL 5432: failed unstarted replacement was removed without deleting volumes, main Docker DB was retained privately on its original network. A first outage harness stopped the named legacy 5434 DB, which correctly did not affect the configured 5545 application connection; it was restored, and that test assumption was corrected. The first copied-DB fixture used tmpfs/dynamic publishing unsuitable for restart persistence, was retired, and was replaced by an owned named volume/fixed mapping. The final restored-copy outage/reconnection passed. These fixture/scope failures are retained, not reclassified as original application defects. Initial Ruff formatting findings were corrected; final scoped checks passed.

## Not executed / remaining scope

Live provider call, original lease release, successful original operator AI admission, real browser/clinical workflows, remote/shared TLS rollout, hosted CI, production load/RPO/RTO/WCAG, native Windows PG reconfiguration, and SonarQube operator/project-data restore verification. No ordinary pytest or migration ran against 5543. Stopped old-profile Stage 4 secret migration/full re-provisioning was not executed. All retained test models/provider responses are identified as synthetic.
