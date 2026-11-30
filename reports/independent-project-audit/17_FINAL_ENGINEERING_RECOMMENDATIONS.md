# 17 — Final Engineering Recommendations

## 1. Verdict

**Functional Prototype** — with MVP-grade engineering scaffolding.

The system starts from a clean environment, its non-AI clinical workflow (patients → encounters → intake → documents → review → audit) works end to end in the browser, it is backed by ~3,300 passing tests, hardened containers and an unusually strict CI. That is more than a typical prototype. But a Minimum Viable Product must deliver its core value proposition, and MediFlow's is *AI-drafted, protocol-grounded clinical documentation*. In live execution that output was empty or corrupted in every observed case (AUD-001), retrieved protocols never reached the document (AUD-002), the no-guideline path is unreachable (AUD-003), and a single provider timeout can disable AI for a user indefinitely (AUD-004).

**What blocks the next level (MVP):** close AUD-001, AUD-002, AUD-003, AUD-004, AUD-005 and demonstrate, on a replayed and a live evaluation set with negatives, that drafts retain record facts and cite retrieved protocols. Estimated ≈ 25–30 person-days (T-00.2, T-01.1–T-01.3, T-02.1, T-02.2, T-03.1). **Advanced MVP / Beta** additionally needs AUD-006/007/008/009/010/011 and the P2 integrity fixes. **Production Candidate** requires the Stage 7 platform (AUD-038), clean images (AUD-036), observability (AUD-028), performance work (AUD-027) and qualified clinical/privacy review.

## 2. Top ten actions, in order

1. **Fix grounding segmentation** so supported facts survive and text is never truncated (T-01.1).
2. **Expire uncertain leases and add backoff** (T-01.2, T-01.3); immediately reconcile the three stuck leases in the developer store through the documented operator path.
3. **Bring the 1,303 DB-backed tests into CI** and fix the two broken/orphaned tests (T-00.2).
4. **Add a cited protocol-guidance section** and validate citations against retrieved chunks (T-02.1).
5. **Add a calibrated relevance threshold** and a visible "No relevant guideline found" path (T-02.2).
6. **Replace evaluation-by-fixture with replayed real outputs** including negatives and injections; block merges on regressions (T-03.1).
7. **Close open registration**; admin invite or IdP (T-01.4), and forward client IPs for throttling (T-01.5).
8. **Complete the audit trail** (denials, reads, downloads, AI executions, export) (T-02.3).
9. **Minimise PHI in prompts** and obtain a provider data-processing agreement before any real data (T-03.2).
10. **Fix integrity defects** (void/payment lock, encounter ownership, admin clinical decisions, header validation, cross-patient pages) (T-02.6).

## 3. Architectural guidance

* Keep the modular monolith; it is appropriate. Move *heavy work* out of the request path: generation into a job queue, embeddings/reranking into a model-serving worker.
* Simplify the grounding contract: have the model return discrete claim objects with source ids and validate those, instead of re-parsing prose with a 1,349-line lexicon.
* Treat the evaluation harness as a product: smaller, replay-driven, run on every PR.
* Make scope explicit (billing, MCP, FR-005 semantics) via ADRs; remove dead paths.
* Replace the SQLite quota store with Redis/Postgres before any multi-instance deployment.

## 4. Process guidance

The prior workflow invested heavily in evidence, signatures and release ceremony (≈108k lines of reports/evidence) while the core AI output regressed unnoticed because CI is provider-free and fixture-based. Rebalance toward **product-level acceptance**: a small set of end-to-end journeys (browser + live/replayed AI) that must pass on every change, with human review of sampled AI outputs.

## 5. What not to do

* Do not rewrite the system — the domain layer, RBAC scoping, idempotency, migrations and infrastructure code are sound.
* Do not relax grounding to "make drafts look full"; fix segmentation and claim structure so safety and usefulness improve together.
* Do not use real patient data until AUD-006/007/008/038 and an independent privacy/clinical review are complete.
