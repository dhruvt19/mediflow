# Error and bug report

| ID | Severity | Confirmed issue | Status |
| --- | --- | --- | --- |
| A01 | P1 | Configured operator AI admission is blocked by uncertain provider leases | Confirmed current operational blocker |
| A02 | P1 | Failed re-ingestion removes existing knowledge before embedding succeeds | Confirmed safe failure reproduction |
| A03 | P1 | Existing shared search/vector services allow anonymous access on all-interface bindings | Confirmed; shared resources intentionally unchanged |
| A04 | P1 | The disposable production deployment cannot complete the real AI workflow as configured | Confirmed configuration/deployment gap |
| A05 | P2 | Container ingestion command lacks its default corpus | Confirmed image execution failure |
| A06 | P2 | OpenCode provider version lookup fails in the built container | Confirmed helper failure; full OpenCode dispatch not attempted |
| A07 | P2 | Health signals report success while knowledge initialization is missing | Confirmed HTTP behavior |
| A08 | P2 | Dependency scans find moderate npm issues and vulnerable host dnspython | Confirmed scanner findings; exploitability unverified |
| A09 | P2 | Vector index compatibility checks dimension without embedding-model identity | Confirmed missing invariant; failure scenario not executed |
| A10 | P1 | Attachment deletion loses bytes before the database transaction succeeds | Confirmed safe failure reproduction |
| A11 | P2 | Full PRGD audit and approval semantics exceed or conflict with current Phase 12 scope | Confirmed scope/documentation mismatch |
| A12 | P2 | Local CI implementation has no matching hosted quality run | Protection verified; matching hosted quality run absent from returned history |
| A13 | P2 | Production non-functional requirements remain largely unverified or absent | Production gaps; capacity and recovery metrics NOT TESTED |
| A14 | P3 | Documentation drift and static-analysis debt remain | Confirmed static-analysis failure and documentation drift |
| A15 | P2 | Precision metric uses returned-result count rather than fixed K | Confirmed metric definition difference |
| A16 | P2 | Out-of-domain retrieval is incorrectly marked as evidence found | Confirmed real-model negative case |

## A01 Configured operator AI admission is blocked by uncertain provider leases

- Severity: P1
- Files/component: backend/app/core/traffic.py; backend/.env (values withheld)
- Evidence: audit/2026-11-19-independent/live-ai.json; quota-readiness.json
- Root cause/observation: The original quota store has three leases, all uncertain; per-user concurrency is three and total concurrency is four. The normal adapter call raises TrafficRejected / usage_limit_exceeded before provider dispatch.
- Impact: Default operator calls are blocked; shared capacity is reduced. This does not establish that every distinct doctor identity is blocked.
- Correction and retest: Confirm each prior provider request has terminated using provider evidence, then use the trusted reconciliation CLI. Retest admission/readiness. Never clear leases merely because time elapsed.
- Status: Confirmed current operational blocker
- Verified source locations: backend/app/core/traffic.py:168

## A02 Failed re-ingestion removes existing knowledge before embedding succeeds

- Severity: P1
- Files/component: backend/app/rag/ingestion.py
- Evidence: audit/2026-11-19-independent/ingestion-loss.json; reproduce_ingestion_loss.py
- Root cause/observation: ingest_chunks deletes the incoming document/version from both indexes before _embed_batches. An embedding exception occurs after deletion.
- Impact: Existing chunks disappear from both indexes on failed same-version re-ingestion. Reproduced entirely with in-memory indexes; no live index was deleted.
- Correction and retest: Embed and validate first, stage complete new versions, switch a consistent active-version pointer, and retain old versions until both indexes succeed. Add rollback/fault tests for every stage.
- Status: Confirmed safe failure reproduction
- Verified source locations: backend/app/rag/ingestion.py:90

## A03 Existing shared search/vector services allow anonymous access on all-interface bindings

- Severity: P1
- Files/component: Running mediflow-elasticsearch and mediflow-qdrant containers; docker-compose.yml
- Evidence: audit/2026-11-19-independent/http-probes.json; initial Docker inventory in audit tool transcript
- Root cause/observation: Existing services still bind 0.0.0.0/[::]; anonymous GET on 9200 and 6333 returns 200. Updating the Compose source does not reconfigure running containers.
- Impact: Potential access from other network hosts depends on firewall/routing, which was not tested. Anonymous local access and non-loopback binding are confirmed; no exfiltration or compromise is claimed.
- Correction and retest: Plan maintenance with backups, client migration and rollback. Enforce loopback/private networking, authenticated scoped access and TLS for shared use. Verify actual running services afterward.
- Status: Confirmed; shared resources intentionally unchanged

## A04 The disposable production deployment cannot complete the real AI workflow as configured

- Severity: P1
- Files/component: compose.stage4.yml; backend/Dockerfile
- Evidence: audit/2026-11-19-independent/http-probes.json; browser-final.txt; browser-encounter.jpg
- Root cause/observation: The container explicitly has no provider key and disables downloads; its configured Qdrant collection is missing. No embedding-model cache or corpus is supplied by this deployment.
- Impact: Generate AI draft fails in the real UI. Pre-visit summary visibly degrades to deterministic history with AI narrative unavailable. This is a deliberately restricted demo configuration, not evidence of a provider outage.
- Correction and retest: Provision a non-production live-AI configuration securely, supply model artifacts and an approved populated collection, then run the complete clinician review/action workflow.
- Status: Confirmed configuration/deployment gap
- Verified source locations: compose.stage4.yml:65

## A05 Container ingestion command lacks its default corpus

- Severity: P2
- Files/component: backend/Dockerfile; backend/app/rag/parsing.py
- Evidence: audit/2026-11-19-independent/container-ingest.log; container-ingest.exit.txt
- Root cause/observation: The image copies app and alembic but omits backend/data. python -m app.rag.cli ingest exits 1 with knowledge_ingestion_failed: Corpus directory does not exist: corpus.
- Impact: The documented default CLI cannot populate knowledge from inside the image. Evaluation datasets are also absent unless supplied externally.
- Correction and retest: Package the required versioned corpus/evaluation assets or provide an explicit mounted ingestion-job contract; test the built image ingestion path.
- Status: Confirmed image execution failure
- Verified source locations: backend/Dockerfile:28

## A06 OpenCode provider version lookup fails in the built container

- Severity: P2
- Files/component: backend/app/llm/client.py; backend/Dockerfile
- Evidence: audit/2026-11-19-independent/container-version.log; container-version.exit.txt
- Root cause/observation: application_version reads /app/pyproject.toml, which the final image does not copy. It raises FileNotFoundError. The OpenCode request-header path calls this helper.
- Impact: The supported OpenCode branch can fail before dispatch in the container. Groq success does not verify this provider branch.
- Correction and retest: Use installed package metadata or package the version resource. Add a built-image test for the OpenCode branch.
- Status: Confirmed helper failure; full OpenCode dispatch not attempted
- Verified source locations: backend/app/llm/client.py:269

## A07 Health signals report success while knowledge initialization is missing

- Severity: P2
- Files/component: backend/app/api/v1/endpoints/knowledge.py; backend/app/api/v1/endpoints/health.py
- Evidence: audit/2026-11-19-independent/http-probes.json
- Root cause/observation: knowledge_health computes ok from reachable only; initialized is ignored. /ready checks DB and quotas but not models, collection readiness or provider configuration.
- Impact: Observed knowledge health status=ok with Qdrant initialized=false, and /ready=200 while real draft generation is unavailable.
- Correction and retest: Define separate core and AI readiness contracts; report missing initialization as degraded/unready and probe required artifacts without paid generation.
- Status: Confirmed HTTP behavior
- Verified source locations: backend/app/api/v1/endpoints/knowledge.py:51, backend/app/api/v1/endpoints/health.py:17

## A08 Dependency scans find moderate npm issues and vulnerable host dnspython

- Severity: P2
- Files/component: frontend/package-lock.json; backend host virtualenv
- Evidence: audit/2026-11-19-independent/npm-audit.json; pip-audit.json; backend-versions.json
- Root cause/observation: npm audit reports seven moderate affected package entries, including transitive minimatch. Host dnspython 2.9.1 has CVE-2026-128089; fix version 2.9.2. The rebuilt image already has 2.9.2.
- Impact: Known dependency advisories, not demonstrated application exploits. The Python advisory concerns malicious WKS zone-file parsing; reachability from this app was not shown.
- Correction and retest: Update the frontend dependency graph deliberately; recreate the host environment from the patched constraints. Rerun scans and regressions. Do not run audit fix --force blindly.
- Status: Confirmed scanner findings; exploitability unverified

## A09 Vector index compatibility checks dimension without embedding-model identity

- Severity: P2
- Files/component: backend/app/rag/infrastructure/qdrant_repository.py; backend/app/rag/embeddings.py
- Evidence: audit/2026-11-19-independent/Source inspection: ensure_ready and chunk_to_payload
- Root cause/observation: The collection validates vector size; chunk payloads do not bind embedding model/version to indexed vectors.
- Impact: Changing to another same-dimension encoder can silently mix incompatible vectors. No such corruption was observed in the golden evaluation.
- Correction and retest: Persist and validate model/revision/normalization fingerprint and corpus generation; reject mismatches and rebuild into a new collection.
- Status: Confirmed missing invariant; failure scenario not executed
- Verified source locations: backend/app/rag/infrastructure/qdrant_repository.py:90

## A10 Attachment deletion loses bytes before the database transaction succeeds

- Severity: P1
- Files/component: backend/app/services/patient_file_service.py
- Evidence: audit/2026-11-19-independent/file-loss.json; reproduce_file_loss.py
- Root cause/observation: delete_file removes storage bytes before repository deletion and audit/commit. Injecting a repository failure leaves a catalog row with no file bytes.
- Impact: Conditional attachment data loss/inconsistent DB-file state. Reproduced in memory by calling the real service method; no user attachment was removed.
- Correction and retest: Use transactional tombstones plus an idempotent post-commit deletion/outbox worker, with recovery and garbage collection. Cover row, audit and commit failures; also address upload rollback orphaning.
- Status: Confirmed safe failure reproduction
- Verified source locations: backend/app/services/patient_file_service.py:170

## A11 Full PRGD audit and approval semantics exceed or conflict with current Phase 12 scope

- Severity: P2
- Files/component: MediFlow_PRGD (2).docx; backend/app/services/records_retrieval_service.py; backend/app/api/v1/endpoints/audit_events.py; README.md
- Evidence: audit/2026-11-19-independent/requirements-extracted.txt; current source
- Root cause/observation: FR-008 asks for every retrieval/agent event and export, while direct record retrieval intentionally has no dedicated audit event and the audit API offers paginated reads, no export endpoint. PRGD FR-005 approval finalizes; current graph approval persists a draft and requires separate submit/finalize. The draft also inconsistently mentions four roles vs two detailed roles.
- Impact: Cannot claim complete PRGD acceptance from Phase 12 tests. Current behavior may be deliberate, but the requirements baseline needs explicit reconciliation.
- Correction and retest: Create an approved requirements-to-test matrix, document deliberate two-step approval and two-role scope, implement required event/export gaps or explicitly amend acceptance.
- Status: Confirmed scope/documentation mismatch
- Verified source locations: backend/app/services/records_retrieval_service.py:13, backend/app/api/v1/endpoints/audit_events.py:27

## A12 Local CI implementation has no matching hosted quality run

- Severity: P2
- Files/component: .github/workflows/ci.yml; working tree
- Evidence: audit/2026-11-19-independent/git-status.txt; git-diff-stat.txt; github-runs.log; github-protection.log
- Root cause/observation: The workflow is untracked and Stage 4 changes are uncommitted locally. A read-only GitHub CLI query returned one historical dependency-graph update, not a run of these quality jobs.
- Impact: Required frontend/backend contexts, strict freshness and administrator enforcement are active on master, independently verified. Successful hosted execution of the current local quality workflow is still unproven; no publication was performed.
- Correction and retest: Review and commit authorized changes, publish a PR, and retain successful hosted checks on its exact head. Add production builds and connected acceptance to the chosen release gate.
- Status: Protection verified; matching hosted quality run absent from returned history
- Verified source locations: .github/workflows/ci.yml:16

## A13 Production non-functional requirements remain largely unverified or absent

- Severity: P2
- Files/component: compose.stage4.yml; backend/app/core/observability.py; PRGD NFRs
- Evidence: audit/2026-11-19-independent/requirements-extracted.txt; operator runbook; inspected configuration
- Root cause/observation: Metrics are process-local, quotas use one host-local SQLite store, services are a monolith, and this stack supplies no SSO/MFA, central alerting, TLS termination or automated backup/WAL policy.
- Impact: No proof of NFR p95 latency, 500 concurrent encounters, availability, RPO/RTO, accessibility AA or cross-browser support. Academic demo acceptance is narrower than a hospital release.
- Correction and retest: Define the deployment target; implement and test identity/TLS/backup restore/observability and load budgets. Formal certification and autonomous clinical decisions remain out of current scope.
- Status: Production gaps; capacity and recovery metrics NOT TESTED
- Verified source locations: backend/app/core/observability.py:3

## A14 Documentation drift and static-analysis debt remain

- Severity: P3
- Files/component: backend/app/services/knowledge_retrieval_service.py; backend/pyproject.toml; docs/phase-12-closeout.md; large source modules
- Evidence: audit/2026-11-19-independent/inventory.json; pylint.log; pylint-summary.json
- Root cause/observation: The knowledge-service docstring says not connected to LangGraph despite graph injection, package descriptions say Phase 1, and closeout says 60 frontend tests vs 209 now passing. Several modules exceed 900 lines. Full app Pylint exits 30 with 84 diagnostics (32 warnings, 38 refactor, 11 convention, 3 error-category reports), including an evaluation durability/publication cycle.
- Impact: Maintainability and onboarding debt. Pylint reports 9.94/10 but this is not a project quality score. Its three E diagnostics are Pydantic model_fields inference and Windows O_DIRECTORY behind a non-Windows guard; they are not reproduced runtime failures. Exact duplicate nonempty file hashes were not found; semantic duplication/dead-code absence is unproven.
- Correction and retest: Triage the retained diagnostics, update current docs and remove the confirmed unused variable/cycle where appropriate; refactor hotspots with regressions. Do not blanket-suppress or treat every static diagnostic as an application bug.
- Status: Confirmed static-analysis failure and documentation drift
- Verified source locations: backend/app/services/knowledge_retrieval_service.py:3

## A15 Precision metric uses returned-result count rather than fixed K

- Severity: P2
- Files/component: backend/app/rag/evaluation.py
- Evidence: audit/2026-11-19-independent/Source precision_at_k: hits / len(ranked)
- Root cause/observation: A query returning one relevant result at K=5 scores 1.0 under this implementation rather than conventional fixed-K precision 0.2.
- Impact: Reported precision can be inflated for short result lists; recall and MRR are separate. Current golden values are explicitly reported under the repository metric contract.
- Correction and retest: Choose/document the metric contract, test sparse retrieval results, version the metric and regenerate comparable baselines.
- Status: Confirmed metric definition difference
- Verified source locations: backend/app/rag/evaluation.py:36

## A16 Out-of-domain retrieval is incorrectly marked as evidence found

- Severity: P2
- Files/component: backend/app/rag/hybrid.py; backend/app/services/knowledge_retrieval_agent.py
- Evidence: audit/2026-11-19-independent/out-of-domain.json; probe_out_of_domain.py
- Root cause/observation: HybridRetriever sets evidence_found=bool(passages), without a calibrated relevance/abstention decision. A real-model lunar-rover bearing maintenance query returned five unrelated hospital-policy passages and evidence_found=true; rerank scores were around -10.8 to -11.3.
- Impact: Violates the intended no-matching-guideline behavior at retrieval/knowledge-context level. This is not evidence that a final harmful clinical answer was generated: downstream grounding remains a separate defense.
- Correction and retest: Evaluate and calibrate a relevance/abstention policy on positive, ambiguous and out-of-domain queries; distinguish retrieved candidates from relevant evidence, and pass no-guideline state to generation. Do not select a universal score threshold from this one sample.
- Status: Confirmed real-model negative case
- Verified source locations: backend/app/rag/hybrid.py:121

## Severity and reproduction boundary

P0 critical findings: 0 confirmed. P1 findings are high-priority, conditional/local blockers or integrity/exposure risks, not claims of an active clinical incident. No patient loss or remote compromise was observed. A02 and A10 use actual service code with in-memory adapters and injected failures. A09, A11-A15 include source-backed invariant/requirements gaps, not newly observed production incidents. Raw scan results identify advisories; application exploitability is not assumed.

To reproduce safely, use the retained helper scripts for A01/A02/A10, the guarded runbook for owned disposable resources, and the exact container/read-only HTTP probes in TEST_EXECUTION_REPORT.md. Never replay migrations, deletes or ordinary schema fixtures against protected/shared storage. Fixes must add regression assertions for the broken invariant, then pass the relevant full guarded suite and image checks.
