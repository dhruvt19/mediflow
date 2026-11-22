# MediFlow production completion roadmap

Version 1.0 - 19 November 2026 - based on the independent audit of e9726a6 plus preserved local Stage 4 changes.

This is a forward-looking delivery plan. No application fixes or fresh runtime audit were performed while preparing it. Starting evidence-based planning scores remain **implementation 79.75%, E2E verification 66.5%, production readiness 42.75%**. The plan contains **14 ordered stages and 101 individually checkable tasks**, covering all **16 audit findings**, the eight functional requirements, the shipped feature surface and the declared production requirements.

## What 100% means

Implementation 100%: every agreed capability and required failure behavior exists, is integrated and meets its acceptance criteria, including data integrity and no-evidence behavior. End-to-end verification 100%: every mandatory scenario is demonstrated across real running UI/BFF/API/database/AI/tool boundaries on the identified candidate, with bounded repeatable evidence. Production readiness 100%: the approved deployment meets security, quality, performance, recovery, operability and release criteria with accountable owners.

100% means all agreed release criteria have been satisfied. It does not mean software can never fail, all future model outputs are correct, or a regulatory certification has been earned. Current scores are weighted planning assessments, not fractions of code or remaining engineering time. Do not promise exact new percentages after a stage before its evidence is reviewed. Requirements must be reconciled without deleting mandatory acceptance criteria to improve the score; any formal scope change gets a separately identified baseline comparison.

## How to follow this roadmap

1. Follow stages 0 through 13 in order. A stage exits only when its gate has evidence. Critical containment in Stage 1 is urgent; do not delay it for cosmetic changes.
2. Stage 2 tooling and later preparatory documentation may proceed on independent isolated resources while external access is pending. Do not run dependent release work as though a blocked prerequisite passed.
3. Security, test automation, telemetry and documentation are continuous: introduce them with each change. Their dedicated later stages verify the complete deployment rather than postponing basic controls until the end.
4. Every task needs an accountable person. Role names below are suggested responsibilities, not an assertion that a staffed team exists. Record assignee, status, dependencies, PR/SHA, acceptance results and evidence links in TASK_LEDGER.json or the team's tracker.
5. Keep all existing source work and audit history. Use synthetic data and owned resources for testing. Never use ordinary schema-reset tests, migrations or checkpoint setup against protected PostgreSQL 5543. No volume prune/reset or blind shared-service restart.
6. Production/shared maintenance uses an owner-approved window, backups, client migration, rollback and actual deployed verification. Do not infer permission to alter shared data from a roadmap checkbox.
7. Fix the real path. Fake providers/hash embeddings are useful deterministic fixtures but cannot satisfy live-provider release proof. Never disable assertions, hide failures, raise budgets to conceal a leak, or silently substitute an empty/mock result.
8. Default task order is the listed order within each stage; the machine ledger records prerequisite task/stage gates. Add any new release-blocking finding discovered during execution to the same traceability/evidence process rather than treating this initial checklist as proof that no other defects can exist.

## Engineering contract for every change

### Python, OOP and maintainable architecture

- Preserve the existing modular architecture where it works. Keep transport/dependencies, application services, domain policies, repositories and external adapters distinct. Do not turn the project into microservices merely to use OOP; resolve NFR-010 explicitly in Stage 0.
- Use composition and small typed Protocol/interfaces at actual seams: LLM client, embedding/retrieval adapters, file storage, admission persistence, clock and background delivery. Preserve behavior through regression tests. Pure validation/transformation logic can remain functions; avoid speculative base classes, trivial getters/setters and layers that only forward calls.
- Put authorization/state-transition/grounding rules in explicit testable policies/services. Keep ORM instances, request objects, untrusted JSON, agent state and public API schemas separate. Use immutable typed value objects where they protect invariants.
- Make transaction and resource ownership visible. Request-scoped DB sessions do not become shared mutable globals; process-scoped model/checkpoint clients have explicit startup/cleanup. Cross-store operations require a documented consistency/reconciliation protocol rather than an assumed distributed transaction.
- Follow [PEP 8](https://peps.python.org/pep-0008/) and consistent public API docstrings/type annotations. PEP 8 allows project-specific guidance to take precedence; retain the repository's documented 100-character formatter limit or agree a change separately instead of reformatting unrelated files. Use four-space indentation, descriptive snake_case/PascalCase/UPPER_CASE names, grouped imports and clear control flow.
- Run the configured Ruff lint/format gates, agreed type checks and reviewed Pylint policy. Triage the existing 84 diagnostics individually; narrow justified inference/platform exceptions are documented. A lint rating is not a correctness/readiness metric.
- Catch failures at meaningful boundaries, preserve typed errors/correlation, use bounded timeouts/retries, and keep secrets/clinical text out of routine logs and metrics. No broad exception handler may quietly report success.

### Frontend, API, database and AI discipline

- Retain strict TypeScript, reusable transport/idempotency contracts and server-side session handling. UI visibility is not backend authorization. Validate both request and response contracts and handle stale/conflicting/uncertain mutations honestly.
- Enforce domain invariants with appropriate SQL constraints/transactions, optimistic/advisory locking where justified and safe migrations. Test lost responses, retries, concurrency and audit atomicity, not only happy-path rows.
- Version model/prompt/schema/grounding/metric/corpus/index contracts. Treat model/document/reviewer text as untrusted. Tool side effects remain deterministic, bounded, authorized and explicitly human confirmed under the product contract.
- Each change includes focused meaningful tests, integration evidence for affected boundaries, migration/rollback effects and updated operator/user documentation. Use small reviewable PRs. Maintainability refactors follow correctness evidence and must not obscure the fixes.

## Ordered stages

## Stage 0 - Freeze the release contract and protect the baseline

Establish what the three 100% scores must prove before implementation changes begin.

**Accountable role:** Technical lead + product owner + clinical reviewer.

**Prerequisites:** None; start here.

**Audit findings:** A11, A13, A14. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `README.md`, `MediFlow_PRGD (2).docx`, `OPERATOR_RUNBOOK.md`, `reports/independent-audit-2026-11-19`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S00.01 Preserve the current work and evidence.** Record commit, complete dirty/untracked diff, audit reports, dependency versions and image digests; review and preserve existing changes before creating a codex/* working branch. No reset or silent overwrite.
- [ ] **S00.02 Approve the functional requirements traceability matrix.** Map FR-001 through FR-008 and every shipped extension to routes, services, database effects, actor permissions, tests and evidence. Resolve two roles versus the draft four-role statement without inventing unsupported roles.
- [ ] **S00.03 Define the exact review and action state machines.** Agree whether graph approval creates a draft followed by explicit submit/finalize, as implemented; update PRGD and UI wording consistently. Define permissions and regeneration/rejection limits. Graph completion never means a real action ran.
- [ ] **S00.04 Approve the production deployment and trust boundary.** Choose hosting/region, data classification, operator access, identity provider, secrets source, provider data-use requirements, supported provider/model configurations and operational owners.
- [ ] **S00.05 Resolve the independent-agent deployment requirement.** NFR-010 currently differs from the modular monolith. Either implement required independently deployable/versioned workers using tested contracts or explicitly approve an amended requirement; retain a clear comparison with the original baseline.
- [ ] **S00.06 Freeze measurable acceptance budgets.** Record retrieval p95 <=2s, complete draft p95 <=8s, >=500 concurrent encounters with an explicit workload definition, 99.5% availability window, RPO <=15 minutes, RTO <=4 hours, WCAG 2.1 AA, browser matrix and tablet >=768px. Do not substitute idle encounters or first-token latency for the stated workload/response targets.
- [ ] **S00.07 Record ownership and safe environment boundaries.** Assign one accountable person to every task and release gate. Protect PostgreSQL 5543 and existing shared services; define independently owned development, CI, staging and production resources with separate identities and data.

**Stage exit gate:** Requirements, deployment target, decision log and acceptance budgets are approved; the existing baseline is reproducible and preserved.

**Retain evidence:** RELEASE_SCOPE.md; REQUIREMENTS_TRACEABILITY.md; ARCHITECTURE_DECISIONS.md; baseline manifest and preserved diff.

## Stage 1 - Contain current exposure and restore controlled AI admission

Reduce immediate operational risk before adding capability. Maintenance changes require ownership, recovery preparation and a controlled window.

**Accountable role:** Backend owner + infrastructure/security operator.

**Prerequisites:** Stage 0

**Audit findings:** A01, A03. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/core/traffic.py`, `backend/app/usage_controls.py`, `backend/app/core/config.py`, `docker-compose.yml`, `compose.stage4.yml`, `scripts/stage4_ops.py`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S01.01 Verify ownership and recovery prerequisites before maintenance.** Inventory actual containers, bindings, clients and credentials without printing secrets. Obtain usable PostgreSQL/search/vector snapshots and a documented recovery/rollback procedure before changing existing services; test restoration of a copy when applicable.
- [ ] **S01.02 Restrict the actual running infrastructure.** Apply private/loopback bindings and authenticated access to the running Elasticsearch and Qdrant services; protect PostgreSQL, SonarQube and other admin surfaces based on actual inventory. Recheck deployed resources, not only Compose text.
- [ ] **S01.03 Provision least-privilege search/vector clients.** Create separate application, ingestion, operator and test identities with required scopes; migrate clients and validate denied unrelated indexes/collections, invalid credentials and anonymous access. Use encrypted transport across shared/remote boundaries.
- [ ] **S01.04 Investigate uncertain provider requests.** For each uncertain lease, use provider logs/status or another reliable terminal-outcome record. Preserve unknown outcomes as blocked capacity; do not infer provider termination from TTL expiry or bypass the original store.
- [ ] **S01.05 Safely reconcile the original quota store.** Use the trusted operator command only after terminal outcome is established; record who reconciled what and why. Verify the original operator and normal authenticated user context can admit a synthetic request within limits.
- [ ] **S01.06 Validate restart and credential-change behavior.** Confirm existing data/indexes survive maintenance, authorized clients reconnect, disallowed users remain denied, readiness reflects uncertainty, and rollback works. Rotate any confirmed exposed credential through a coordinated client migration.

**Stage exit gate:** Anonymous infrastructure access is denied in the target boundary; existing data is preserved; original configured AI admission is verified or remains an explicitly blocking dependency.

**Retain evidence:** sanitized service/binding inventory; backup/rollback evidence; authentication/authorization probe results; provider reconciliation audit and original-store smoke result.

## Stage 2 - Establish reproducible environments and enforced engineering gates

Make every later change reviewable and reproducibly tested. Build the gate machinery early; expand it with later-stage tests.

**Accountable role:** Maintainers + CI/DevOps owner.

**Prerequisites:** Stage 0

**Audit findings:** A08, A12, A14. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `.github/workflows/ci.yml`, `backend/pyproject.toml`, `backend/constraints-runtime-py312-linux.txt`, `backend/run_offline_tests.py`, `backend/phase12_e2e`, `frontend/package-lock.json`, `scripts`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S02.01 Reproduce a clean installation.** Install from a clean checkout/container using supported Python/Node versions, npm lockfile and compatible Python constraints. Resolve the current Windows host versus pinned Linux runtime differences; retain exact versions and provenance.
- [ ] **S02.02 Resolve dependency advisories deliberately.** Update the affected frontend dependency graph and host dnspython environment; scan the actual production images, not just a developer virtualenv. Test compatibility and document any independently assessed residual advisory without claiming a clean scan.
- [ ] **S02.03 Publish reviewed quality workflows.** With repository publication authorized, commit reviewed workflow/source changes and run frontend/backend required checks on the exact PR head. Independently verify branch protection; its previous existence is not proof of a new successful run.
- [ ] **S02.04 Add the complete release-check structure.** Require lint/format, strict frontend types, frontend production build, backend tests, image builds, artifact/secret/dependency checks and the appropriate guarded connected suites. Keep provider-free PR checks separate from bounded, credentialed release evaluations.
- [ ] **S02.05 Provision fresh guarded test resources.** Create a reproducible CI/staging provisioner that owns its databases, search/vector namespaces and cleanup scope. Preserve identity checks and protected-DB guards; remove dependence on one engineer's private acceptance identity as an onboarding prerequisite.
- [ ] **S02.06 Make red gates visible.** Unexpected skips, missing required services, absent evaluation evidence, broken imports or failed assertions fail the correct gate. Test gate behavior with isolated deliberate failures; retain the original failure output.
- [ ] **S02.07 Triage all deeper static-analysis findings.** Review all 84 Pylint diagnostics: fix actual unused code/complexity/cyclic dependency debt, test implicated behavior, and document narrow justified platform/inference exceptions. Introduce agreed gradual backend typing checks at external boundaries; no blanket suppressions or invented zero-warning success.
- [ ] **S02.08 Apply the engineering change contract.** Use small problem-focused changes with code review, meaningful regression tests, migration/rollback notes when needed, and updated docs. Do not conduct a wholesale rewrite while fixing the blockers.

**Stage exit gate:** A clean environment builds, hosted checks run on the current head, negative gates fail as intended, and a repeatable isolated acceptance environment exists.

**Retain evidence:** clean install/build logs and dependency manifests; hosted PR check URLs/head SHA; guarded test provisioner evidence; Pylint triage ledger and typing baseline.

## Stage 3 - Repair data integrity before extending the pipeline

Close the two reproduced data-loss scenarios and verify transaction boundaries across all affected stores.

**Accountable role:** Backend + RAG/storage owner.

**Prerequisites:** Stage 2

**Audit findings:** A02, A10, A11. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/rag/ingestion.py`, `backend/app/services/patient_file_service.py`, `backend/app/services/file_storage.py`, `backend/app/repositories`, `backend/app/models`, `backend/alembic`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S03.01 Turn both reproduced failures into regression tests.** Retain the safe ingestion-loss and attachment-loss reproductions as assertions of the desired invariant; demonstrate failure before fixing them. Add real disposable-store tests to complement in-memory fault injection.
- [ ] **S03.02 Design a recoverable knowledge-generation lifecycle.** Define staged/validated/active/retired generations and one authoritative publication record. Every retrieval request captures one active generation and queries that generation in both indexes. Do not claim a SQL transaction atomically commits Qdrant and Elasticsearch.
- [ ] **S03.03 Implement safe ingestion publication.** Parse/chunk/embed/validate before publishing; stage both indexes, verify counts/content/fingerprints, then atomically publish the generation record. Retain the previous generation until readers and rollback are safe. Serialize or compare-and-swap concurrent publishers.
- [ ] **S03.04 Cover update, delete and partial failure.** Embedding failure, delete/upsert failure, partial backend success, timeout, process crash, replay and concurrent ingestion preserve the last usable corpus. Removed documents and superseded versions disappear from the active generation without deleting a still-active reader's data.
- [ ] **S03.05 Implement a durable attachment deletion protocol.** Commit an authorized tombstone/outbox job with the catalog/audit change, then perform idempotent physical deletion after commit; or implement an equally recoverable documented design. Row/audit/commit failures cannot delete bytes required by a surviving row.
- [ ] **S03.06 Make attachment upload/rollback recoverable.** Use temporary objects, measured checksums/size and an explicit commit/compensation lifecycle. Failed row/audit/commit paths do not publish missing files; reconcile abandoned/orphan objects safely with owned retention rules.
- [ ] **S03.07 Audit domain invariants and concurrency.** Verify FK/check/unique constraints, appointment overlap, document/proposal version conflicts, invoice/payment invariants for shipped billing, idempotency replay authorization and transaction/audit atomicity. Add migrations only for demonstrated gaps and rehearse them on disposable databases.
- [ ] **S03.08 Prove outbox and consistency recovery.** Kill/restart at every publish/delete/commit boundary; retry and duplicate delivery must converge to one domain outcome and the required audit record. Operators can inspect/retry failed work without bypassing authorization or erasing evidence.

**Stage exit gate:** Both original loss reproductions pass as preservation tests; real-store crash/rollback/replay tests prove the documented consistency protocol.

**Retain evidence:** failure-injection regression results; generation/state transition design; owned migration/rollback rehearsal; outbox recovery and storage reconciliation evidence.

## Stage 4 - Make the deployable artifact complete and accurately ready

Ensure a clean deployed image can actually serve the supported capabilities.

**Accountable role:** DevOps + backend/AI owner.

**Prerequisites:** Stage 2, Stage 3

**Audit findings:** A04, A05, A06, A07, A09. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/Dockerfile`, `frontend/Dockerfile`, `compose.stage4.yml`, `backend/app/api/v1/endpoints/health.py`, `backend/app/api/v1/endpoints/knowledge.py`, `backend/app/rag/runtime.py`, `backend/app/llm/client.py`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S04.01 Package or explicitly mount required data assets.** Supply approved versioned corpus/evaluation assets through the image or a documented ingestion job/mount. The built-image default ingestion path succeeds on owned indexes; no developer checkout is implicitly required.
- [ ] **S04.02 Fix version metadata inside the image.** Use installed package metadata or a packaged version resource. Exercise the actual OpenCode header/dispatch branch in the image with controlled transport; verify every provider mode claimed as supported.
- [ ] **S04.03 Provision pinned model artifacts.** Record embedding/reranker model revisions, dimension, tokenizer/normalization, checksums and licensing/operational approval. Provide reproducible model cache acquisition and startup prewarming; do not depend on surprise production downloads.
- [ ] **S04.04 Validate index/model compatibility.** Persist model/corpus/parser/chunker generation fingerprints; reject same-dimension but different-model vectors. Check both search/vector schemas, indexes, required metadata filters, corpus generation and usable document counts.
- [ ] **S04.05 Provision provider and application secrets securely.** Use the approved secret mechanism with environment separation, restricted access and a tested rotation procedure. Validate real supported model access, timeout, output/context limits and admission-store initialization without logging credentials.
- [ ] **S04.06 Separate liveness, core readiness and AI readiness.** Liveness indicates a running process; core readiness covers required DB/admission dependencies; AI readiness adds required index initialization, active corpus/model compatibility and provider configuration. Return clear degraded/unready states without making paid model calls on every health probe.
- [ ] **S04.07 Verify the entire built stack from clean state.** Build immutable identifiable images, apply owned migrations explicitly, start with no source bind mounts, exercise BFF/API/DB and bounded real-AI smoke, then prove graceful shutdown and restart. Container UID, health checks and private bindings remain enforced.

**Stage exit gate:** The production artifact can ingest/retrieve/generate in an isolated real-AI environment, and missing required dependencies produce truthful readiness states.

**Retain evidence:** image digests and asset/model manifests; built-image ingestion/provider tests; positive/negative readiness matrix; clean-stack startup/shutdown evidence.

## Stage 5 - Make retrieval relevant, abstaining and measurably correct

Close the no-matching-guideline defect and establish trustworthy retrieval evaluation.

**Accountable role:** RAG/AI evaluation owner.

**Prerequisites:** Stage 3, Stage 4

**Audit findings:** A09, A15, A16. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/rag/hybrid.py`, `backend/app/rag/retrievers.py`, `backend/app/rag/reranker.py`, `backend/app/rag/filters.py`, `backend/app/rag/evaluation.py`, `backend/app/evaluation`, `backend/data/knowledge`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S05.01 Version the retrieval metric contract.** Define fixed-K precision, recall, MRR and duplicate/short-result/no-relevant-label handling. Test the metric mathematics and publish a new version/baseline; do not silently compare incompatible historical metrics.
- [ ] **S05.02 Build a representative labeled retrieval set.** Retain the 15 positive goldens and add held-out paraphrases, ambiguous/no-match/out-of-domain queries, metadata exclusions, conflicting/outdated sources, near-duplicates and document update/delete cases. Record label owners and corpus version; avoid evaluation-set tuning leakage.
- [ ] **S05.03 Calibrate a relevance and abstention decision.** Distinguish retrieved candidates from relevant approved evidence. Choose thresholds or another validated relevance decision using labeled data, with per-model/version provenance; do not derive a universal cutoff from the single rover query or assume raw reranker scores are probabilities.
- [ ] **S05.04 Propagate the no-evidence contract end to end.** An unrelated query, excluded/retired source or insufficient relevant evidence produces evidence_found=false/no-guideline state and an honest UI/draft response. The model cannot turn the presence of top-K neighbors into an institutional recommendation.
- [ ] **S05.05 Validate provenance and source authority.** Citations resolve only to the passages actually retrieved from the approved active generation. Check document version/effective date/department filters, source access policy, unknown/duplicate citation IDs, contradictory passages and outdated policy handling.
- [ ] **S05.06 Compare and tune retrieval strategies.** Measure lexical/semantic/hybrid/rerank behavior on the same held-out contract. Tune chunking/query instructions/fusion/candidate counts/reranking only with evidence. Evaluate bounded parallel backend requests if needed for latency, preserving shared filters, deadlines and generation consistency.
- [ ] **S05.07 Create release-blocking quality budgets.** Agree numeric retrieval/relevance/abstention thresholds with domain reviewers before release; require no regression beyond the approved tolerance. Re-run positive/negative lifecycle cases against real models/backends and publish failures, sample sizes and confidence limitations.

**Stage exit gate:** The rover negative case abstains, positive evidence remains retrievable, model/generation compatibility is enforced, and the held-out release evaluation meets approved thresholds.

**Retain evidence:** versioned metric tests/baselines; labeled held-out dataset and reviewer provenance; real-model positive/negative evaluation; document lifecycle/citation/filter evidence.

## Stage 6 - Complete every supported LLM capability and its safety boundary

Prove real-model behavior for the actual product features, including failure and degraded modes.

**Accountable role:** AI/backend owner + domain reviewer.

**Prerequisites:** Stage 1, Stage 4, Stage 5

**Audit findings:** A01, A04, A06, A16. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/llm`, `backend/app/services/intake_questioning.py`, `backend/app/services/documentation_agent.py`, `backend/app/services/knowledge_retrieval_agent.py`, `backend/app/services/pre_visit_summary_service.py`, `backend/app/services/clinical_proposal_service.py`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S06.01 Validate the supported provider contracts.** Test authentication/model entitlement, schema/refusal/truncation handling, malformed JSON, 429/5xx/timeout, Retry-After behavior, bounded retries and cancellation uncertainty for every advertised provider configuration. Retire unsupported modes explicitly rather than leaving broken runtime branches.
- [ ] **S06.02 Enforce request, context and cost budgets.** Bound total attempts, prompt/context size, retrieved passages, output tokens, duration and per-user/global spend/call budgets. Record actual usage where available; estimate cost with dated approved pricing rather than invented numbers. Do not switch providers/regions silently.
- [ ] **S06.03 Verify progressive intake with a real LLM.** Question selection/completion stays deterministic; LLM wording/extraction is schema-validated and restricted to explicitly stated permitted fields. Test missing/ambiguous/declined answers, contradictions, unsafe instructions, state persistence and encounter transfer with the actual API actor.
- [ ] **S06.04 Verify real query and documentation agents.** Trace authorized records -> query -> relevant retrieval/abstention -> schema-validated draft -> patient/citation grounding. Missing assessment/plan evidence remains clinician-required; labels distinguish draft and human-authored content. Unsupported claims fail safely.
- [ ] **S06.05 Verify pre-visit narrative and proposal generation.** Exercise real supported generators and document-fact extraction, evidence references, conflicting/gap information and proposal decisions. Missing provider or evidence yields the documented degraded/empty/failed result, not fabricated clinical facts or a hidden mock.
- [ ] **S06.06 Test untrusted input and output comprehensively.** Test prompt injection from intake, records, reviewer feedback and retrieved documents; forged citations, numeric/negation/temporal changes, cross-patient facts, diagnosis/prescribing and unauthorized tool instructions. Preserve independent backend policy checks.
- [ ] **S06.07 Version and evaluate the AI contract.** Bind provider/model/prompt/schema/grounding lexicon/dataset/index versions to evidence. Use held-out synthetic cases plus qualified domain review for answer support and abstention; calibrate any automated judge and do not treat its scores as clinical truth.
- [ ] **S06.08 Demonstrate original production-path admission.** Run bounded synthetic calls through the real authenticated application/actor quota path and after restart. A successful temporary audit-store adapter call alone cannot satisfy this task; neither live release checks nor retries may bypass quotas.

**Stage exit gate:** Every shipped AI feature has real-provider success, honest no-evidence/degraded behavior and bounded negative-case evidence through the application contracts.

**Retain evidence:** provider contract tests and usage/cost records; real intake/draft/summary/proposal evaluations; versioned grounding/injection evidence; original actor/admission-path results.

## Stage 7 - Close domain workflows, durable orchestration, action and audit requirements

Make the product state machines and real side effects complete, authorized, recoverable and traceable.

**Accountable role:** Backend/orchestration owner.

**Prerequisites:** Stage 3, Stage 5, Stage 6

**Audit findings:** A10, A11, A13. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/orchestration`, `backend/app/workflow_actions`, `backend/app/mcp`, `backend/app/services/workflow_orchestration_service.py`, `backend/app/services/workflow_action_service.py`, `backend/app/services/audit_service.py`, `backend/app/api/v1/endpoints`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S07.01 Prove the document state machine.** Exercise draft/edit/submit/reject/reopen/regenerate/approve/finalize according to the approved contract, including empty rejection reason, attempt bounds, stale revision, conflicting doctor edits and attempts against a closed encounter.
- [ ] **S07.02 Complete explicit action proposal and execution.** Implement any required follow-up/slot proposal gaps, deterministic validation, conflicts and required alternative-slot behavior. Real tasks/appointments/communication drafts execute only after human authorization; graph mock completion is never shown as actual action success.
- [ ] **S07.03 Prove exactly-once logical effects under retries.** Test duplicate requests, different user replay, changed assignment, response loss, concurrent submission and process crash. One logical action creates at most one domain side effect and the required authoritative execution/audit result.
- [ ] **S07.04 Verify checkpoint/domain consistency and resumption.** Restart before/after checkpoints, review interrupts and domain commits; reconstruct runtime from durable state; reconcile partial outcomes without replaying unauthorized work. Preserve immutable revision history and explicit failure/recovery state.
- [ ] **S07.05 Complete the mandatory audit event inventory.** Capture agreed agent/retrieval/read/denial/generation/review/action events with actor, timestamp, outcome and references. Distinguish operational telemetry from authoritative audit; mutation events share the domain transaction and read/denial auditing has an explicit durable failure policy.
- [ ] **S07.06 Deliver secure audit query/export and retention.** Provide the agreed admin filters/export behavior, authorization, pagination, safe metadata and tamper-resistant storage. Test export content/privacy and CSV formula handling if CSV is chosen; document retention/access and immutable-store recovery.
- [ ] **S07.07 Keep MCP capabilities explicit and trustworthy.** Retain the closed read registry and service authorization. Test unknown/forbidden tools, forged identity metadata, bounded resources and real SDK dispatch. If remote access or LLM-selected tools are required, implement a real authenticated trust boundary before exposure; no arbitrary SQL or implicit mutation tools.
- [ ] **S07.08 Verify shipped record extensions.** Complete patient files/download/delete, medications, counselling and shipped billing/invoices/payments with scoped authorization, validation, consistency and audit. Optional PRGD status does not exempt a feature that remains enabled in the release from security/correctness checks.

**Stage exit gate:** Every required domain workflow reaches the correct persisted/audited result after normal, concurrent, denied and interrupted execution; no mock is counted as a real action.

**Retain evidence:** approved state diagrams and workflow tests; concurrency/idempotency/response-loss evidence; checkpoint recovery matrix; audit completeness/export and MCP boundary evidence.

## Stage 8 - Finish frontend integration, usability and accessibility

Expose the real backend state accurately and make all supported user journeys usable.

**Accountable role:** Frontend + accessibility/QA owner.

**Prerequisites:** Stage 4, Stage 6, Stage 7

**Audit findings:** A04, A07, A11, A13, A14. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `frontend/app`, `frontend/components`, `frontend/lib`, `frontend/tests`, `frontend/proxy.ts`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S08.01 Map every route and control to real behavior.** Inventory pages/BFF routes/components and verify each button, search/filter, form, review action, file flow and navigation target. Remove or explicitly label any placeholder; do not show completed work based on a mock or a successful HTTP wrapper alone.
- [ ] **S08.02 Verify complete role-scoped views.** Admin/assigned doctor/other doctor/inactive/expired sessions see and can act on only their authorized resources. Server/API checks enforce policy independently of hidden controls; a changed assignment or stale session does not leak cached/replayed records.
- [ ] **S08.03 Complete resilient mutation and session UX.** Validate date/numeric fields, loading/empty/error/degraded/no-evidence states, 401/403/404/409/413/429/5xx, retry guidance and idempotent uncertain outcomes. Distinguish unknown from absent clinical information; no duplicate mutation on retry or refresh.
- [ ] **S08.04 Deliver usable evidence and review surfaces.** Show draft status, source passage/version references, patient facts, unsupported/insufficient sections, conflicts, review history and explicit finalize/action status. Clearly distinguish AI suggestion from a clinician decision and actual recorded side effect.
- [ ] **S08.05 Verify keyboard and assistive-technology access.** Test labels, focus order/restoration, modal traps, error association, screen-reader names, contrast and accessible dynamic feedback against the agreed WCAG 2.1 AA core-workflow criteria; automated scanning alone does not close the manual criteria.
- [ ] **S08.06 Verify responsive and browser support.** Exercise intake/review at >=768px tablet and defined desktop sizes, plus supported smaller layouts if advertised; test the latest two supported major versions of Chrome/Edge/Safari/Firefox. Record any platform limitation explicitly rather than claiming all-browser proof from one browser.
- [ ] **S08.07 Externalize strings and profile UI behavior.** Externalize UI strings for future localization as required by NFR-015 without promising uncommitted translations. Check pagination, bounded fetching/name lookup, bundle behavior, render/accessibility regressions and cancellation/cleanup under navigation.

**Stage exit gate:** All shipped journeys use real backend contracts, pass the supported browser/device/assistive criteria, and communicate failures/clinical provenance honestly.

**Retain evidence:** route/control traceability checklist; role and state screenshots/network outcomes; accessibility manual/automated results; browser/device matrix and frontend performance evidence.

## Stage 9 - Complete production identity, security and privacy verification

Close the agreed production security boundary. Early containment remains mandatory from Stage 1; this stage completes and independently verifies the full control set.

**Accountable role:** Security + identity/infrastructure owner.

**Prerequisites:** Stage 1, Stage 2, Stage 4, Stage 7, Stage 8

**Audit findings:** A03, A08, A11, A13. **Score areas:** P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/security`, `backend/app/dependencies/auth.py`, `backend/app/dependencies/rbac.py`, `backend/app/core`, `frontend/app/api/auth`, `frontend/lib/session.ts`, `scripts`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S09.01 Approve and test the threat model.** Cover browser/BFF/API, actors and tenants if applicable, database/checkpoints, upload storage, model provider, corpus ingestion, MCP trust, outbox workers, backups, operators and CI supply chain. Select an applicable OWASP ASVS control set and record evidence per control.
- [ ] **S09.02 Implement hospital identity requirements.** Integrate approved OIDC/SSO and MFA with current role/assignment enforcement. Test provisioning, deprovisioning, role changes, logout/revocation expectations, session expiry, inactivity and break-glass policy if required; no admin self-registration privilege escalation.
- [ ] **S09.03 Verify sessions and all request boundaries.** Test JWT/cookie/CSRF-or-equivalent origin controls, CORS/trusted proxy configuration, login abuse/user enumeration, injection/XSS, pagination/resource limits and authorization-before-read/replay. Apply transport/body limits at edge/BFF/API where buffering can occur.
- [ ] **S09.04 Enforce encryption and secret lifecycle.** Meet the approved TLS 1.2+ and encryption-at-rest requirements for DB, search/vector data, attachments, checkpoints and backups. Test certificate verification/renewal and credential rotation; use scoped runtime identities and restricted operator/CI secret access.
- [ ] **S09.05 Harden uploaded-file handling.** Enforce bounded streaming/allocation, storage quotas, safe opaque names, permitted formats/content checks and safe download headers; define scanning/quarantine policy from the threat model. Do not execute or automatically ingest arbitrary patient attachments into the policy corpus.
- [ ] **S09.06 Verify privacy and provider data boundaries.** Minimize patient identifiers/context sent externally, approve provider retention/region/data-use settings or agreements, restrict sensitive traces/exports, and establish retention/deletion/legal-hold handling consistent with the actual deployment requirements. Never infer compliance certification from code tests.
- [ ] **S09.07 Run application and supply-chain security verification.** Scan current source, dependencies, images and relevant Git history for secrets/vulnerabilities; review exposed endpoints and infrastructure policies. Triage exploitability and remediate all release-blocking findings; document reviewed exceptions with owners and expiry.

**Stage exit gate:** The defined security controls are independently evidenced; no unresolved release-blocking exposure, privilege or sensitive-data flaw remains.

**Retain evidence:** threat model and selected ASVS verification; SSO/MFA/session lifecycle tests; encryption/secret rotation and privacy evidence; source/image/DAST/secret scan and remediation results.

## Stage 10 - Prove complete end-to-end workflows on the release candidate

Close the 33.5% unverified E2E criterion gap using real running components and persisted outcomes.

**Accountable role:** QA owner + AI/backend/frontend owners.

**Prerequisites:** Stage 4, Stage 5, Stage 6, Stage 7, Stage 8, Stage 9

**Audit findings:** A04, A11, A12, A16. **Score areas:** E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/phase12_e2e`, `backend/tests`, `frontend/tests`, `.github/workflows/ci.yml`, `scripts`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S10.01 Build a true deployment E2E harness.** Start immutable frontend/API images, owned PostgreSQL/checkpointer, authenticated search/vector services, real pinned local models and a bounded real provider configuration. Keep deterministic fake suites for PR speed, but clearly separate them from these real-provider release runs.
- [ ] **S10.02 Run the complete clinician happy path.** Browser admin intake -> identify/register -> progressive interview -> encounter transfer/assignment -> doctor authorized records -> relevant retrieval -> real draft -> review/edit -> explicit finalize -> authorized real action. Verify each UI request, API result, DB mutation, source reference and audit event.
- [ ] **S10.03 Run alternate product outcomes.** Cover reject, bounded regeneration, no relevant protocol, missing/contradictory data, unavailable provider, unavailable retrieval backend and deterministic degraded summaries. No unknown or failed outcome may be presented as clinical completion.
- [ ] **S10.04 Run adversarial authorization and concurrency cases.** Cover cross-patient/doctor reads, writes and replay; forged tokens/role fields; deactivated/expired users; stale version conflicts; duplicate action submissions; scheduling collisions and idempotency after a lost response.
- [ ] **S10.05 Run deployment fault/recovery journeys.** Interrupt API/model/database/search/vector/file storage at defined boundaries and restart. Validate no lost approved records, duplicate side effects, exposed cross-scope data, incorrect active generation or silent reversion to fake output.
- [ ] **S10.06 Run every enabled extension and UI transport path.** Verify uploads/downloads/deletions, medication/counselling records, summaries/proposals, appointments, audit export and enabled billing. Capture actual BFF-to-API network outcomes with safe correlation IDs; do not substitute direct service calls for browser coverage.
- [ ] **S10.07 Make results repeatable and independently reviewable.** Record release SHA/image digests, versions, scenario IDs, actors, expected/actual states, timings, provider usage, screenshots and sanitized logs. Repeat nondeterministic AI cases under a predeclared sampling/acceptance policy; no pass-by-rerunning or discarded failures.

**Stage exit gate:** Every required functional E2E scenario passes on the same candidate with real providers and persisted outcomes; required skips/blocked/mocked functional paths remain incomplete. Load, disaster-recovery and final rollout evidence are completed in Stages 11-13.

**Retain evidence:** release E2E scenario inventory and results; sanitized browser/network/API/DB/audit evidence; fault/recovery and repeat-run evidence; real-provider budget/usage manifest.

## Stage 11 - Meet performance, concurrency and reliability budgets

Prove the agreed workload rather than scaling the architecture by assumption.

**Accountable role:** Performance/backend/AI + infrastructure owner.

**Prerequisites:** Stage 4, Stage 5, Stage 6, Stage 7, Stage 9, Stage 10

**Audit findings:** A01, A13. **Score areas:** E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/db/session.py`, `backend/app/core/traffic.py`, `backend/app/rag`, `backend/app/orchestration`, `backend/app/evaluation`, `frontend/lib`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S11.01 Define and instrument the representative workload.** Use realistic synthetic clinical workflows, corpus sizes, data volumes, provider quotas and concurrency mix. Record sample sizes, warm/cold state, queue time, resource saturation, p50/p95/p99, error rates and provider latency separately.
- [ ] **S11.02 Profile before optimizing.** Measure SQL/query plans/indexes and N+1 lookups, connection/checkpoint pools, ingestion/embedding batches, sequential retrieval/reranking, frontend transport/rendering and worker saturation. Tie each optimization to a measured bottleneck and regression benchmark.
- [ ] **S11.03 Satisfy retrieval and drafting latency contracts.** Demonstrate p95 retrieval <=2s and complete document draft <=8s under the approved workload, or resolve the requirement before claiming completion. Prewarm/cache/version models safely; isolate CPU-heavy inference or add suitable capacity only when measurement justifies it.
- [ ] **S11.04 Verify >=500 concurrent encounters as defined.** Run the agreed active workload with correct authorization, data invariants and resource bounds. Measure queue delay/backpressure and failure behavior; 500 stored or idle records do not prove 500 concurrent active workflows.
- [ ] **S11.05 Make admission safe across the chosen topology.** A multi-host deployment requires one authoritative transactional/distributed admission store with atomic quotas/leases and preserved uncertainty semantics. An approved single-host boundary must be enforced and cannot be advertised as multi-host support. Test worker crashes, duplicate requests and shared budgets.
- [ ] **S11.06 Complete bounded jobs, retries and workflow recovery.** For outbox/ingestion/agent workers, define retries/backoff/deadlines, concurrency, poison-job handling, reconciliation and operator visibility. Validate model/provider outages, request cancellation, graceful draining, restart and pool/resource cleanup without unbounded loops.
- [ ] **S11.07 Exercise the availability architecture.** Validate rolling restart/node loss/backpressure and dependency failures against the availability design. Instrument the approved SLI and define the representative observation window to collect with Stage 12 monitoring and accept in Stage 13; a short load test alone does not prove 99.5% ongoing availability.

**Stage exit gate:** Latency, active concurrency, bounded resource use and designed fault recovery meet approved budgets with correct data/authorization; topology matches admission/persistence guarantees. Final operational availability observation remains a Stage 13 requirement.

**Retain evidence:** workload definition and load/soak reports; before/after profiling and query evidence; topology/quota/worker fault tests; availability/failure budget evidence.

## Stage 12 - Prove monitoring, backup and disaster recovery operations

Make the system supportable after release, with tested restoration rather than backup files alone.

**Accountable role:** Operations/SRE + data owner.

**Prerequisites:** Stage 3, Stage 4, Stage 7, Stage 9, Stage 11

**Audit findings:** A13. **Score areas:** P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `backend/app/core/observability.py`, `backend/app/core/logging.py`, `scripts`, `OPERATOR_RUNBOOK.md`, `compose.stage4.yml`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S12.01 Aggregate privacy-safe telemetry.** Export correlated request/workflow/agent traces, bounded-cardinality metrics and structured logs across workers/containers. Include provider errors/usage/latency, retrieval abstention, DB/pool performance, outbox/queue depth and generation/version context without patient text or secret labels.
- [ ] **S12.02 Deliver dashboards and tested alerts.** Define SLIs/SLOs and dashboards for readiness, clinical workflow failures, AI quality/latency, provider quota/cost, queue saturation, storage/index health and backup lag. Trigger a controlled fault and prove alert delivery, ownership, escalation and recovery notification.
- [ ] **S12.03 Automate and monitor PostgreSQL recovery assets.** Implement daily full/base backups plus continuous WAL archiving under the approved policy; encrypt, restrict and retain off-host copies with integrity/lag checks. Cover domain and LangGraph checkpoint storage and the encryption keys/configuration needed to restore.
- [ ] **S12.04 Back up all non-PostgreSQL state consistently.** Define recoverable snapshots/rebuild manifests for Qdrant/Elasticsearch, active generation/model assets, attachments, outbox/admission state and required configuration. Restoring DB records without corresponding attachment/index state is not successful recovery.
- [ ] **S12.05 Run an isolated full restoration and PITR drill.** Restore into independent resources to a selected point and verify data/checkpoint/file/index consistency, human-review resumability, authorization and action deduplication. Measure actual RPO <=15 minutes and RTO <=4 hours, including detection, keys, restore and application validation.
- [ ] **S12.06 Verify application and schema rollback.** Rehearse compatible expand/contract migrations, backup safety, image/config rollback and a safe roll-forward path when a destructive downgrade is inappropriate. Preserve new clinical/audit data; rollback is not a database reset.
- [ ] **S12.07 Publish and rehearse operating runbooks.** Cover startup/migrations, provider uncertainty, failed ingestion, outbox/file reconciliation, key/cert rotation, scaling limits, incident response, quality regression, restore and on-call handoff. A second engineer performs clean setup and a recovery exercise without private undocumented machine state.

**Stage exit gate:** Alerts reach an accountable operator, and a measured isolated restore/PITR plus rollback rehearsal meets the approved objectives for the complete application state.

**Retain evidence:** telemetry dashboards and alert-delivery evidence; backup/WAL schedules, integrity and lag records; timed full restore/PITR consistency results; rollback and independent operator rehearsal.

## Stage 13 - Independently accept, release and close all three scores

Close the evidence ledger on an immutable release candidate and establish ongoing ownership.

**Accountable role:** Release owner + QA/security/operations + clinical/product reviewer.

**Prerequisites:** Stage 0, Stage 1, Stage 2, Stage 3, Stage 4, Stage 5, Stage 6, Stage 7, Stage 8, Stage 9, Stage 10, Stage 11, Stage 12

**Audit findings:** A01, A02, A03, A04, A05, A06, A07, A08, A09, A10, A11, A12, A13, A14, A15, A16. **Score areas:** I, E, P (I = implementation, E = end-to-end verification, P = production readiness).

**Existing implementation touchpoints:** `docs`, `reports`, `.github/workflows/ci.yml`, `README.md`, `OPERATOR_RUNBOOK.md`. New modules/migrations are named during the relevant design review; these touchpoints are not a claim that proposed features already exist.

- [ ] **S13.01 Complete the independent final review.** Review the changed and previously insufficiently reviewed critical code/configuration, requirement-to-test map, dependency/security results and all audit finding reproductions. Confirm every finding has a verified fix or an approved requirement interpretation that does not hide a remaining mandatory defect.
- [ ] **S13.02 Run the complete candidate acceptance set.** Use one identified release SHA/image/model/corpus/prompt manifest for clean installs, lint/types/static checks, unit/component/API/DB tests, all guarded suites, real-provider E2E/evaluation, security, browser/accessibility, load and restore evidence. No mandatory failed/skipped/blocked case is counted complete.
- [ ] **S13.03 Obtain domain and operational UAT acceptance.** Qualified clinical reviewers inspect representative synthetic/de-identified drafts, citations, insufficiency, review decisions and workflows; product/security/operations accept their criteria and residual non-blocking risks. Formal certification is not implied or silently added.
- [ ] **S13.04 Rehearse deployment, rollback and bounded rollout.** Deploy the immutable candidate to staging, verify migration/restore/rollback, then perform the approved limited production rollout with monitoring, stop/rollback conditions and named ownership. Validate critical functions in the actual target deployment under approved data/credential boundaries.
- [ ] **S13.05 Observe the agreed release stability window.** Review real operational signals, quality/abstention failures, workload and incident evidence over the defined window. Close or roll back release blockers; do not declare readiness solely because the deployment command succeeded.
- [ ] **S13.06 Recalculate each score from accepted evidence.** Keep the original ten category weights for comparison. For every category independently verify implementation, E2E and production exit criteria. Set each to 100 only when all mandatory relevant tasks pass; overall weighted totals then equal 100/100/100. No automatic percentage increments for code written, test counts, deferred mandatory scope or calendar time.
- [ ] **S13.07 Hand over the released system and maintenance plan.** Deliver architecture/API/state diagrams, environment and asset manifests, setup/deployment/rollback/restore runbooks, traceability and tests, quality/security reports, known non-blocking limitations, ownership, patch/model-change evaluation cadence and next review date.

**Stage exit gate:** Every applicable gate is accepted with candidate-specific proof, the target deployment passes UAT/operational acceptance, and all original weighted criteria independently score 100.

**Retain evidence:** signed/recorded release acceptance and evidence index; final finding-to-fix verification ledger; release/rollout/rollback manifest; final three-score calculation and handover.

## Complete required release scenario catalog

Use this as the minimum release test inventory. Map each scenario to automated/manual steps, expected outcomes and candidate evidence; extend it when a requirement or threat model adds cases. Each scenario must include positive and denied/invalid behavior where applicable.

1. Identity/session lifecycle: login/logout, wrong credentials, inactive/deprovisioned user, token tampering/expiry, role changes, SSO/MFA, ordinary and privilege-boundary session handling.
2. Patient/encounter access: create/read/update/search/pagination, assignment changes, other-doctor/nonexistent IDs, closed encounter mutations and cross-patient references.
3. Manual/progressive intake: identity match/register, demographics, incomplete/ambiguous/declined/conflicting answers, restart, LLM wording/extraction, completion and exactly-once encounter transfer.
4. Authorized records and extensions: history, medications, files and enabled counselling/billing records; correct missing/unknown states and no cross-scope content in cached/replayed responses.
5. Knowledge lifecycle: initialize, ingest, repeated ingest, update/remove, metadata exclusions, model mismatch, concurrent publication, both-backend failure/timeout and recovery to a consistent active generation.
6. Retrieval: labeled relevant/near-match/no-match/out-of-domain queries; positive goldens, sparse/duplicate results, source authority/version/effective date and irrelevant-candidate abstention.
7. LLM contracts: supported providers, unavailable/missing key, rate limits, token/context budgets, refusal, malformed/truncated output, retry ceilings and uncertain cancellation/admission recovery.
8. AI documentation and context: authorized facts, correct citations, unsupported/conflicting/no-evidence sections, injection/forged citations and numeric/temporal/negation adversarial cases.
9. Human review: editing, required rejection reason, bounded regeneration, revision history, stale concurrent reviews, explicit submit/finalize semantics and no unauthorized finalization.
10. Real actions: task/appointment/communication draft proposal/confirmation, scheduling conflict/alternative as required, duplicates, crash/response loss and no action from a graph mock alone.
11. Summaries/proposals: real generation, source references, conflicts/gaps, degraded/empty states, proposed versus human-recorded decisions and no diagnostic/prescribing authority.
12. Audit and MCP: complete qualifying events, mutation atomicity, denial/read policy, append-only protection, scoped query/export, closed tool catalog, caller trust and forbidden tool attempts.
13. Files: valid/invalid/oversized/chunked uploads, safe names/content/download headers, interrupted upload, DB/audit/commit failure, deferred deletion replay and restore consistency.
14. Frontend/BFF: every shipped route/control, form/date/numeric validation, real network errors, auth redirect, loading/empty/insufficient states, responsive browser and accessibility matrix.
15. Deployment/operations: clean install, actual image paths, migration compatibility, artifact/model readiness, worker/node restart, graceful drain, dependency outage, encryption/key rotation and secret handling.
16. Production budgets: representative active concurrency/latency/load/soak, quotas and cost/backpressure, alert delivery, measured PITR/full-state restore and safe release rollback.

## Evidence required to set the three scores to 100

Keep the original category weights below. For EACH category record separate implementation, E2E and production acceptance results and links. Existing implementation scores of 100 do not authorize skipping new regressions or production checks. Mandatory open/failed/blocked criteria prevent 100 in the corresponding category. A requirement cannot be silently reclassified as optional after a failure.

- **Authentication and encounter-scoped RBAC - weight 12%:** stages 0, 1, 2, 7, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Patients, encounters and manual intake - weight 12%:** stages 0, 3, 7, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Progressive intake and encounter transfer - weight 8%:** stages 0, 4, 6, 7, 8, 9, 10, 11, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Clinical documents, review and regeneration - weight 15%:** stages 0, 3, 6, 7, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Hybrid RAG and ingestion - weight 15%:** stages 0, 1, 3, 4, 5, 6, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **LLM generation and grounding - weight 13%:** stages 0, 1, 2, 4, 5, 6, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Durable orchestration, actions and MCP - weight 10%:** stages 0, 2, 3, 4, 6, 7, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Audit trail and data integrity - weight 5%:** stages 0, 1, 3, 7, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Frontend workflows and usability - weight 5%:** stages 0, 2, 4, 6, 7, 8, 9, 10, 11, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.
- **Testing, packaging and operations - weight 5%:** stages 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13. Implementation: required behavior/invariants verified. E2E: required scenario catalog cases pass across real boundaries. Production: applicable identity/privacy, capacity, recovery, monitoring and deployment criteria evidenced. Record all three separately.

For metric M: total(M) = sum(category_weight x accepted_category_score(M)) / 100. The scores remain estimates until criterion evidence is independently reviewed. Reaching 100 requires all ten category scores to equal 100 for that metric; do not award planned or automatically interpolated stage percentages.

### Final implementation acceptance

- [ ] All FR-001 through FR-008 and enabled release feature contracts are implemented with explicit failure handling and correct authorization.
- [ ] All 16 audit findings are resolved and retested under the accepted requirement interpretation; no mandatory correctness work is deferred.
- [ ] Required image/provider/corpus/model/index paths work from a clean deployment; no production-path placeholder is mislabeled as real behavior.
- [ ] Ingestion, attachments, domain transactions, audit and action idempotency survive their failure/retry/concurrency contracts.
- [ ] OOP/PEP 8/type/static review and maintainability acceptance are met without superficial abstractions or suppressed failures.

### Final E2E acceptance

- [ ] Every applicable release scenario passes on the same immutable candidate across real UI/BFF/API/database/models/provider/tool boundaries.
- [ ] Supported alternate/denied/no-evidence/degraded and recovery journeys have evidence; fake/in-memory checks are clearly supplementary.
- [ ] Required live cases have no unexplained skip/block/failure; repeat-run AI results meet the predeclared quality policy.
- [ ] Evidence independently demonstrates persisted/audited results and correct UI state, not merely plausible model text or server startup.

### Final production acceptance

- [ ] Target-deployment security/identity/privacy/encryption and supply-chain controls pass the selected verification set.
- [ ] Agreed latency, active concurrency, availability observation and resource/cost budgets are met.
- [ ] Central telemetry, delivered alerts, accountable on-call response and model/quality monitoring work.
- [ ] Full-state backup/PITR restoration meets measured RPO/RTO and migration/application rollback is rehearsed.
- [ ] Browser/accessibility/UAT, domain review, deployment rollout and independent handover gates are accepted.
- [ ] Ongoing patching, credential/model changes, re-evaluation, incident response and periodic restore tests have owners and schedules.

## Non-functional requirement closure map

- NFR-001 performance: Stages 0 and 11; measured retrieval/draft p95 targets, not single samples.
- NFR-002 scalability: Stages 0, 4, 7 and 11; defined >=500 active-encounter workload and correct multi-host admission if deployed that way.
- NFR-003 availability: Stages 0, 11, 12 and 13; approved SLI window, failure budget and observed operations.
- NFR-004 checkpointed recovery: Stages 3, 7, 10, 11 and 12; interruption/restart without lost approved outcomes or duplicates.
- NFR-005 transport/at-rest encryption: Stages 0, 1, 9 and 12; include indexes, checkpoints, files and backups.
- NFR-006 hospital SSO/OIDC/MFA: Stages 0, 8, 9 and 10.
- NFR-007 scoped authorization: Stages 3, 6, 7, 8, 9 and 10 across services, tools, exports and replay.
- NFR-008 safeguard alignment: Stages 0, 9 and 13; a documented control/privacy boundary, no unsupported certification claim.
- NFR-009 WCAG 2.1 AA: Stages 8, 10 and 13, including manual criteria.
- NFR-010 independently deployable/versioned agents: resolve in Stage 0, implement/test retained requirements in Stages 4, 7 and 11; no silent exemption for the monolith.
- NFR-011 operational dashboards: instrumentation begins with changes; complete agent/error/latency/queue dashboards and delivery in Stage 12.
- NFR-012 centralized correlated logging: Stages 4, 6, 7, 10 and 12 with privacy/cardinality controls.
- NFR-013 RPO/RTO: Stages 0, 1, 12 and 13; full-state measured restore <=15-minute RPO and <=4-hour RTO.
- NFR-014 daily backups/continuous WAL: Stage 12, with monitored integrity/lag and restoration proof.
- NFR-015 externalized UI text: Stage 8; future multilingual capability is not the same as shipping translations now.
- NFR-016 latest-two-version browser support: Stages 8, 10 and 13.
- NFR-017 tablet usability >=768px: Stages 8, 10 and 13.

## Scope boundaries and conditions

Autonomous diagnosis, prescribing/dosage decisions, direct patient-facing triage, new insurer/payment integrations, external calendars, mobile apps, shipping additional languages and formal regulatory certification are not automatically added to the current Phase 12 baseline. Hospital operational/identity requirements explicitly present in the PRGD remain production gates unless formally reconciled. Existing enabled billing/counselling/medication/file features must still be correct and secure. Real clinical deployment requires the applicable qualified organizational review; this roadmap does not itself establish clinical efficacy or certification.

The graph's mock action node does not have to become an autonomous LLM tool caller to reach the agreed current scope: the supported real deterministic action API can satisfy it once human authorization, persistence, idempotency and E2E behavior are proven. If product requirements change, update traceability and acceptance explicitly before implementing new tool powers.

## Safe starting validation commands

These are known baseline checks from the audited repository, not claims they were rerun while writing this roadmap. Use the documented supported environment. Never replace the guarded runner with ordinary pytest against protected storage.

```powershell
# From the repository root
& backend/.venv/Scripts/python.exe -m ruff check backend
& backend/.venv/Scripts/python.exe -m ruff format --check backend
& backend/.venv/Scripts/python.exe backend/run_offline_tests.py

# From frontend
npx --no-install next typegen
npm run type-check
npm run lint
npm test -- --pool=threads --maxWorkers=2
npm run build
```

Use OPERATOR_RUNBOOK.md for the identity/ownership-guarded disposable stack and phase12_e2e documentation for guarded connected/lifecycle/security/regression commands. New provisioning, failure-injection, real-provider evaluation and release commands are implemented and reviewed in their assigned tasks; do not invent successful output or substitute a developer's unverified environment.

## Scheduling and progress rules

No exact completion date is justified before the release contract, hosting, provider access, clinical/identity/security reviewers and engineering capacity are agreed. Estimate tasks after their dependencies and designs are known. Track blocked external work separately and continue independent isolated work. Do not equate the 20.25% implementation remainder with 20.25% of total effort: production evidence, identity, performance and recovery can take longer than the remaining feature code.

Use one task record per ID: assignee; status (Pending/In progress/Blocked/Implemented/Awaiting verification/Accepted); dependencies; PR/head SHA; migration/rollback effect; test/evaluation results; evidence location; reviewer; acceptance date; unresolved risk. Implemented and Accepted are different states. Recalculate the three scores at stage gates only from reviewed evidence, preserving the audit baseline.

## Technical references used for the plan

- [PEP 8](https://peps.python.org/pep-0008/) defines Python style conventions and recognizes project-specific guidance. This roadmap's OOP/transaction recommendations are engineering decisions applied to MediFlow, not requirements claimed to come from PEP 8.
- [OWASP ASVS](https://asvs.owasp.org/) supplies a requirements framework for application security verification. Select applicable controls in the threat model; using the checklist does not certify the product.
- [PostgreSQL 16 continuous archiving and PITR](https://www.postgresql.org/docs/16/continuous-archiving.html) documents base-backup/WAL recovery. Test the repository's actual deployed version/configuration and full application consistency.
- [OpenTelemetry signals](https://opentelemetry.io/docs/concepts/signals/) describes telemetry signals such as traces, metrics and logs. Export/aggregation, privacy, alerting and operating ownership still require implementation and verification.

## Companion files

EXECUTION_CHECKLIST.md is the concise stage/task tracker. TASK_LEDGER.json contains the same task IDs and acceptance criteria for automation or importing into a tracker. Both are planning artifacts: every new task is Pending until its own acceptance is demonstrated. The earlier audit and raw evidence remain unchanged.
