# MediFlow completion assessment — 19 November 2026

Scope is the Phase 12 academic product. The draft PRGD is excluded. This reassessment retains the baseline feature weights and uses the assignment's five-point scoring scale. Implementation: 100 for scoped implementation with supporting evidence, 75 where an acceptance or operational gap remains, 50 for partial, 25 for scaffolding, 0 for absent or nonfunctional. E2E: 100 for representative cross-boundary coverage of the scoped core, 75 for substantial integration with a missing boundary or breadth, 50 for synthetic/offline evidence when an essential live boundary is outstanding, 25 for limited smoke, 0 for none. Production: 100 requires demonstrated release operation and relevant controls, 75 strong controls with residual operational evidence, 50 disposable operational evidence, 25 partial controls with a critical unresolved boundary, 0 no release evidence.

| Feature | Weight | Implementation | E2E | Production | Evidence / open boundary |
|---|---:|---:|---:|---:|---|
| Authentication and RBAC | 7 | 100 | 100 | 75 | R11 guarded auth, R6 login, local production validation |
| Clinical core records | 13 | 100 | 75 | 50 | R6 synthetic writes/finalization; full browser CRUD breadth unverified |
| Medications, files, billing, counselling | 7 | 100 | 75 | 50 | Connected harness and R13 billing; browser breadth unverified |
| Orchestration and human review | 9 | 100 | 100 | 50 | R6 human review, R13/R14 checkpoint and lifecycle evidence |
| PostgreSQL record retrieval | 5 | 100 | 75 | 50 | Guarded connected coverage; production restore and workload pending |
| Hybrid RAG | 8 | 100 | 75 | 25 | R10 citation and five Stage 4 authenticated integration tests; shared rollout open |
| Grounded documentation | 12 | 75 | 50 | 25 | R9/R6 synthetic and offline; R15 live acceptance outstanding |
| Deterministic workflow actions | 6 | 100 | 75 | 50 | R7 separate approved dispatcher; limited production-boundary evidence |
| In-process MCP | 3 | 100 | 75 | 50 | R13 authorization plus isolated integration |
| Evaluation harness | 7 | 100 | 75 | 25 | Guarded suite and preserved failed benchmark; current live gate outstanding |
| Interview, pre-visit, proposals | 7 | 100 | 75 | 50 | R8 explicit transfer and guarded tests; browser breadth unverified |
| Frontend workflows | 8 | 100 | 75 | 50 | Build, smoke and R6 browser path; cross-browser and accessibility breadth unverified |
| Security controls | 5 | 75 | 75 | 50 | Guarded security, authorization and invalid config; shared search exposure remains |
| Release engineering | 3 | 75 | 75 | 50 | R16–R20; hosted CI and shared rollout remain open |

Each column is the sum of weight × score divided by 100. The raw totals are 9,500, 7,600 and 4,500. **Implementation 95% (5 points pending), E2E 76% (24 points unverified), production 45% (55-point gap).** Scores are judgment against the stated rubric, not measured coverage or engineering time. Confidence is medium because some evidence predates Stage 4 and live, hosted and shared acceptance remain outstanding. Stage 4 has its own independent 87.26% acceptance calculation.

- [x] R1–R14 scoped engineering verification. Stage 2/3 reports retain limits and earlier failures.
- [x] R17 isolated images and startup controls, R19 isolated observability, R20 operator runbook.
- [ ] R16 hosted PR head checks. Release engineering.
- [ ] R18 shared Elasticsearch hardening and verified restore. Shared service owner.
- [ ] R15 authorized source-pinned live-model acceptance. Provider and evaluation owners.
- [ ] Rerun the current unfiltered guarded regression and security suites after reviewing the release snapshot.
- [ ] Close dependency, recovery, monitoring and staging acceptance for the proposed release.

## Historical baseline — 17 November 2026

The previous worksheet is retained for traceability. Its scores and checklist relate to the earlier checkout.


# Project completion tracker

Date: 17 November 2026. Scope for the percentages: the Phase 12 academic product in `README.md` and `docs/phase-12-closeout.md`. The July 2026 PRGD is a draft and is not the denominator.

## Scoring rules

Each feature gets three scores from 0 to 100:

- Functional: the behavior exists in the current tree and is consistent with passing offline tests or direct inspection.
- End-to-end verified: this session, or a preserved run that was not superseded, showed the behavior across its real boundary. Historical failed benchmarks count as evidence of non-acceptance, not as a pass.
- Production: the feature could be operated with secrets, persistence, failure handling, and release controls that were actually present.

Weights sum to 100. They follow criticality in the academic workflow, not file count.

| Feature | Weight | Functional | E2E | Production | Weight x functional | Weight x E2E | Weight x production |
|---|---:|---:|---:|---:|---:|---:|---:|
| Authentication and RBAC | 7 | 85 | 40 | 40 | 595 | 280 | 280 |
| Clinical core records | 13 | 88 | 35 | 40 | 1144 | 455 | 520 |
| Medications, files, billing, counselling | 7 | 82 | 25 | 35 | 574 | 175 | 245 |
| Orchestration and human review | 9 | 82 | 20 | 35 | 738 | 180 | 315 |
| PostgreSQL record retrieval | 5 | 80 | 15 | 35 | 400 | 75 | 175 |
| Hybrid RAG | 8 | 72 | 35 | 25 | 576 | 280 | 200 |
| Grounded documentation | 12 | 68 | 30 | 20 | 816 | 360 | 240 |
| Deterministic workflow actions | 6 | 65 | 15 | 25 | 390 | 90 | 150 |
| In-process MCP | 3 | 75 | 15 | 25 | 225 | 45 | 75 |
| Evaluation harness | 7 | 78 | 50 | 25 | 546 | 350 | 175 |
| Interview, pre-visit, proposals | 7 | 74 | 20 | 30 | 518 | 140 | 210 |
| Frontend workflows | 8 | 80 | 55 | 30 | 640 | 440 | 240 |
| Security controls | 5 | 74 | 45 | 30 | 370 | 225 | 150 |
| Release engineering | 3 | 40 | 25 | 15 | 120 | 75 | 45 |
| Total | 100 | | | | 7652 | 3170 | 3020 |

Functional implementation = 7652 / 100 = **76.5%**. Pending against that score = **23.5%**.

Verified end-to-end = 3170 / 100 = **31.7%**. Unverified against that score = **68.3%**.

Production readiness = 3020 / 100 = **30.2%**. Gap against that score = **69.8%**.

These three pending figures are not additive. The same unfinished live rehearsal sits in more than one score.

## Confidence

Medium. The offline suite, frontend build, browser login, and read-only catalogs are direct evidence. Authenticated workflows, checkpoint startup, retrieval relevance, and the current model were not run. The full PRGD was available as a draft and was not used as the percentage base because its role and deployment statements conflict with the implemented two-role monolith.

## Feature checklist

- [x] Doctor registration and password login, with JWT and an httpOnly cookie
- [x] Administrator provisioning command, separate from public registration
- [x] Password 72-byte policy. Unit tests passed this session
- [ ] Password reset, MFA, and SSO. Out of the academic scope unless the PRGD is adopted
- [ ] Login timing no longer reveals unknown emails
- [x] Patient, encounter, intake, document, and appointment models, migrations, and screens
- [ ] Those clinical writes verified through the API in this audit
- [x] Medication, file, invoice, payment, and counselling modules
- [ ] Those extension writes verified through the UI in this audit
- [x] LangGraph intake, records, knowledge, documentation, and human-review interrupt
- [ ] A workflow resumed on the recovery or acceptance database in this audit
- [x] Hybrid RAG clients and a 43-item index that answers health checks
- [ ] A relevance-checked retrieval query in this audit
- [x] Grounding for citations, measurements, instructions, and conflicts. Offline tests passed
- [ ] Full live-model acceptance. The preserved benchmark failed. One pilot case is not acceptance
- [x] Deterministic action handlers for appointments, tasks, and drafts
- [ ] Action execution screen, and a graph node that is not the Phase 3 mock
- [x] In-process MCP runtime wired in the application lifespan
- [ ] MCP authorization tests re-run this session
- [x] Dataset 1.4.0, lexicon 1.2.0, and a 1.4.0 baseline file
- [ ] Candidate 1.5.0 promoted. It is intentionally not the default
- [x] Frontend production build on the second attempt
- [x] Unauthenticated dashboard redirect observed in the browser
- [ ] Authenticated browser rehearsal
- [ ] Next.js version cleared by the security gate
- [ ] CI pipeline
- [ ] Application container and a production configuration
- [ ] Current working tree committed without secrets
- [ ] Guarded connected suite run against a database that still has clinical tables

## Categories

| Feature | Category | Remaining work |
|---|---|---|
| Auth and RBAC | B, with a P2 timing gap | Dummy-hash login, then DB-backed auth tests |
| Clinical core | B | Run CRUD on a disposable database |
| Record extensions | B | Same, plus the connected billing tests |
| Orchestration | B | Start only against storage that may receive checkpoint setup |
| Record retrieval | B | Execute one scoped retrieval |
| Hybrid RAG | C | Query the live indexes and record relevance |
| Grounded LLM | D for acceptance, B for offline controls | Fact preservation, then a new benchmark |
| Workflow actions | C | UI or an explicit documented API rehearsal |
| MCP | B | Re-run authorization tests |
| Evaluation | B | Do not promote 1.5.0 until reviewed |
| Interview and proposals | C | The intake transfer is still a separate step |
| Frontend | B | Authenticated browser pass after the API is up |
| Security controls | C | Next.js upgrade, login timing, Compose exposure |
| Release | D | Commit, CI, image, and a safe test database |

Category A would require implementation, integration, and a passing execution check. Nothing user-facing earned A this session except isolated controls such as the password policy and the unauthenticated route guard. Those are parts of features, not whole features.
