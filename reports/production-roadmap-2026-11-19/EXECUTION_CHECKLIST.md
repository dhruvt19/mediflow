# MediFlow ordered execution checklist

Baseline: I 79.75%, E 66.5%, P 42.75%. All new tasks start pending. Use the detailed roadmap for acceptance criteria, protected-resource rules and evidence requirements.

## Stage 0 - Freeze the release contract and protect the baseline

Owner role: Technical lead + product owner + clinical reviewer. Prerequisites: None.

- [ ] **S00.01** Preserve the current work and evidence
- [ ] **S00.02** Approve the functional requirements traceability matrix
- [ ] **S00.03** Define the exact review and action state machines
- [ ] **S00.04** Approve the production deployment and trust boundary
- [ ] **S00.05** Resolve the independent-agent deployment requirement
- [ ] **S00.06** Freeze measurable acceptance budgets
- [ ] **S00.07** Record ownership and safe environment boundaries

Gate: Requirements, deployment target, decision log and acceptance budgets are approved; the existing baseline is reproducible and preserved.

## Stage 1 - Contain current exposure and restore controlled AI admission

Owner role: Backend owner + infrastructure/security operator. Prerequisites: 0.

- [ ] **S01.01** Verify ownership and recovery prerequisites before maintenance
- [ ] **S01.02** Restrict the actual running infrastructure
- [ ] **S01.03** Provision least-privilege search/vector clients
- [ ] **S01.04** Investigate uncertain provider requests
- [ ] **S01.05** Safely reconcile the original quota store
- [ ] **S01.06** Validate restart and credential-change behavior

Gate: Anonymous infrastructure access is denied in the target boundary; existing data is preserved; original configured AI admission is verified or remains an explicitly blocking dependency.

## Stage 2 - Establish reproducible environments and enforced engineering gates

Owner role: Maintainers + CI/DevOps owner. Prerequisites: 0.

- [ ] **S02.01** Reproduce a clean installation
- [ ] **S02.02** Resolve dependency advisories deliberately
- [ ] **S02.03** Publish reviewed quality workflows
- [ ] **S02.04** Add the complete release-check structure
- [ ] **S02.05** Provision fresh guarded test resources
- [ ] **S02.06** Make red gates visible
- [ ] **S02.07** Triage all deeper static-analysis findings
- [ ] **S02.08** Apply the engineering change contract

Gate: A clean environment builds, hosted checks run on the current head, negative gates fail as intended, and a repeatable isolated acceptance environment exists.

## Stage 3 - Repair data integrity before extending the pipeline

Owner role: Backend + RAG/storage owner. Prerequisites: 2.

- [ ] **S03.01** Turn both reproduced failures into regression tests
- [ ] **S03.02** Design a recoverable knowledge-generation lifecycle
- [ ] **S03.03** Implement safe ingestion publication
- [ ] **S03.04** Cover update, delete and partial failure
- [ ] **S03.05** Implement a durable attachment deletion protocol
- [ ] **S03.06** Make attachment upload/rollback recoverable
- [ ] **S03.07** Audit domain invariants and concurrency
- [ ] **S03.08** Prove outbox and consistency recovery

Gate: Both original loss reproductions pass as preservation tests; real-store crash/rollback/replay tests prove the documented consistency protocol.

## Stage 4 - Make the deployable artifact complete and accurately ready

Owner role: DevOps + backend/AI owner. Prerequisites: 2, 3.

- [ ] **S04.01** Package or explicitly mount required data assets
- [ ] **S04.02** Fix version metadata inside the image
- [ ] **S04.03** Provision pinned model artifacts
- [ ] **S04.04** Validate index/model compatibility
- [ ] **S04.05** Provision provider and application secrets securely
- [ ] **S04.06** Separate liveness, core readiness and AI readiness
- [ ] **S04.07** Verify the entire built stack from clean state

Gate: The production artifact can ingest/retrieve/generate in an isolated real-AI environment, and missing required dependencies produce truthful readiness states.

## Stage 5 - Make retrieval relevant, abstaining and measurably correct

Owner role: RAG/AI evaluation owner. Prerequisites: 3, 4.

- [ ] **S05.01** Version the retrieval metric contract
- [ ] **S05.02** Build a representative labeled retrieval set
- [ ] **S05.03** Calibrate a relevance and abstention decision
- [ ] **S05.04** Propagate the no-evidence contract end to end
- [ ] **S05.05** Validate provenance and source authority
- [ ] **S05.06** Compare and tune retrieval strategies
- [ ] **S05.07** Create release-blocking quality budgets

Gate: The rover negative case abstains, positive evidence remains retrievable, model/generation compatibility is enforced, and the held-out release evaluation meets approved thresholds.

## Stage 6 - Complete every supported LLM capability and its safety boundary

Owner role: AI/backend owner + domain reviewer. Prerequisites: 1, 4, 5.

- [ ] **S06.01** Validate the supported provider contracts
- [ ] **S06.02** Enforce request, context and cost budgets
- [ ] **S06.03** Verify progressive intake with a real LLM
- [ ] **S06.04** Verify real query and documentation agents
- [ ] **S06.05** Verify pre-visit narrative and proposal generation
- [ ] **S06.06** Test untrusted input and output comprehensively
- [ ] **S06.07** Version and evaluate the AI contract
- [ ] **S06.08** Demonstrate original production-path admission

Gate: Every shipped AI feature has real-provider success, honest no-evidence/degraded behavior and bounded negative-case evidence through the application contracts.

## Stage 7 - Close domain workflows, durable orchestration, action and audit requirements

Owner role: Backend/orchestration owner. Prerequisites: 3, 5, 6.

- [ ] **S07.01** Prove the document state machine
- [ ] **S07.02** Complete explicit action proposal and execution
- [ ] **S07.03** Prove exactly-once logical effects under retries
- [ ] **S07.04** Verify checkpoint/domain consistency and resumption
- [ ] **S07.05** Complete the mandatory audit event inventory
- [ ] **S07.06** Deliver secure audit query/export and retention
- [ ] **S07.07** Keep MCP capabilities explicit and trustworthy
- [ ] **S07.08** Verify shipped record extensions

Gate: Every required domain workflow reaches the correct persisted/audited result after normal, concurrent, denied and interrupted execution; no mock is counted as a real action.

## Stage 8 - Finish frontend integration, usability and accessibility

Owner role: Frontend + accessibility/QA owner. Prerequisites: 4, 6, 7.

- [ ] **S08.01** Map every route and control to real behavior
- [ ] **S08.02** Verify complete role-scoped views
- [ ] **S08.03** Complete resilient mutation and session UX
- [ ] **S08.04** Deliver usable evidence and review surfaces
- [ ] **S08.05** Verify keyboard and assistive-technology access
- [ ] **S08.06** Verify responsive and browser support
- [ ] **S08.07** Externalize strings and profile UI behavior

Gate: All shipped journeys use real backend contracts, pass the supported browser/device/assistive criteria, and communicate failures/clinical provenance honestly.

## Stage 9 - Complete production identity, security and privacy verification

Owner role: Security + identity/infrastructure owner. Prerequisites: 1, 2, 4, 7, 8.

- [ ] **S09.01** Approve and test the threat model
- [ ] **S09.02** Implement hospital identity requirements
- [ ] **S09.03** Verify sessions and all request boundaries
- [ ] **S09.04** Enforce encryption and secret lifecycle
- [ ] **S09.05** Harden uploaded-file handling
- [ ] **S09.06** Verify privacy and provider data boundaries
- [ ] **S09.07** Run application and supply-chain security verification

Gate: The defined security controls are independently evidenced; no unresolved release-blocking exposure, privilege or sensitive-data flaw remains.

## Stage 10 - Prove complete end-to-end workflows on the release candidate

Owner role: QA owner + AI/backend/frontend owners. Prerequisites: 4, 5, 6, 7, 8, 9.

- [ ] **S10.01** Build a true deployment E2E harness
- [ ] **S10.02** Run the complete clinician happy path
- [ ] **S10.03** Run alternate product outcomes
- [ ] **S10.04** Run adversarial authorization and concurrency cases
- [ ] **S10.05** Run deployment fault/recovery journeys
- [ ] **S10.06** Run every enabled extension and UI transport path
- [ ] **S10.07** Make results repeatable and independently reviewable

Gate: Every required functional E2E scenario passes on the same candidate with real providers and persisted outcomes; required skips/blocked/mocked functional paths remain incomplete. Load, disaster-recovery and final rollout evidence are completed in Stages 11-13.

## Stage 11 - Meet performance, concurrency and reliability budgets

Owner role: Performance/backend/AI + infrastructure owner. Prerequisites: 4, 5, 6, 7, 9, 10.

- [ ] **S11.01** Define and instrument the representative workload
- [ ] **S11.02** Profile before optimizing
- [ ] **S11.03** Satisfy retrieval and drafting latency contracts
- [ ] **S11.04** Verify >=500 concurrent encounters as defined
- [ ] **S11.05** Make admission safe across the chosen topology
- [ ] **S11.06** Complete bounded jobs, retries and workflow recovery
- [ ] **S11.07** Exercise the availability architecture

Gate: Latency, active concurrency, bounded resource use and designed fault recovery meet approved budgets with correct data/authorization; topology matches admission/persistence guarantees. Final operational availability observation remains a Stage 13 requirement.

## Stage 12 - Prove monitoring, backup and disaster recovery operations

Owner role: Operations/SRE + data owner. Prerequisites: 3, 4, 7, 9, 11.

- [ ] **S12.01** Aggregate privacy-safe telemetry
- [ ] **S12.02** Deliver dashboards and tested alerts
- [ ] **S12.03** Automate and monitor PostgreSQL recovery assets
- [ ] **S12.04** Back up all non-PostgreSQL state consistently
- [ ] **S12.05** Run an isolated full restoration and PITR drill
- [ ] **S12.06** Verify application and schema rollback
- [ ] **S12.07** Publish and rehearse operating runbooks

Gate: Alerts reach an accountable operator, and a measured isolated restore/PITR plus rollback rehearsal meets the approved objectives for the complete application state.

## Stage 13 - Independently accept, release and close all three scores

Owner role: Release owner + QA/security/operations + clinical/product reviewer. Prerequisites: 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12.

- [ ] **S13.01** Complete the independent final review
- [ ] **S13.02** Run the complete candidate acceptance set
- [ ] **S13.03** Obtain domain and operational UAT acceptance
- [ ] **S13.04** Rehearse deployment, rollback and bounded rollout
- [ ] **S13.05** Observe the agreed release stability window
- [ ] **S13.06** Recalculate each score from accepted evidence
- [ ] **S13.07** Hand over the released system and maintenance plan

Gate: Every applicable gate is accepted with candidate-specific proof, the target deployment passes UAT/operational acceptance, and all original weighted criteria independently score 100.

