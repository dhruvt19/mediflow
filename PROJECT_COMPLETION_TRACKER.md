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
