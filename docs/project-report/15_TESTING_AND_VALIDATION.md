# Testing and validation

## Fresh execution ledger - 21 November 2026

The existing Windows Python 3.12 backend virtual environment and existing frontend dependencies were used. No package was installed. Commands ran in this checkout and logs are retained under `docs/project-report/evidence/`. The backend runner explicitly clears live-provider credentials/flags, uses port 9 dummy database URLs, blocks offline-network behavior through its guard, and excludes ordinary destructive conftest fixtures. Its temporary state is separate from preserved application storage.

| Command | Prerequisite / environment | Result | Evidence |
| --- | --- | --- | --- |
| backend/.venv/Scripts/python.exe backend/run_offline_tests.py --junitxml=../docs/project-report/evidence/offline-tests.xml | Existing venv; audited offline manifest; no live services | Exit 0; 1395 passed; 1 deselected; separate 14 guards passed | evidence/offline-tests.log; offline-tests.xml |
| npm run type-check | Existing frontend node_modules; frontend working directory | Exit 0 | evidence/frontend-typecheck.log |
| npm run lint | Existing frontend node_modules; frontend working directory | Exit 0 | evidence/frontend-lint.log |
| npm test -- --reporter=default | Existing Vitest/jsdom; default configured suite | Exit 0; 12 files, 209 tests passed | evidence/frontend-tests.log |
| python docs/project-report/build_inventory.py | Python standard library; read-only source parsing | 897 file records; 513 Python ASTs; zero parse errors | evidence/source-inventory.json |
| backend/.venv/Scripts/python.exe docs/project-report/extract_contracts.py | Test environment; no lifespan/DB connection | 89 operations, 70 paths, 22 ORM tables extracted | evidence/openapi.json; database-metadata.json |


The main backend test selection took 267.46 seconds and reported 18 warnings; separate guards took 1.83 seconds with two warnings. Warnings include deprecated Starlette 413 naming, deprecated AnyIO alias use and assertion-rewrite ordering. The frontend test summary reported 74.81 seconds. These are test-suite elapsed times, not application request latencies or service throughput benchmarks. Counts can differ from older reports because the inspected working tree and test selection have evolved.

The JUnit output applies to the first selection; the runner's separate guard suite is evidenced in the log. The 1 deselection is an intentional database-only authorization case, not a test pass. Frontend connected PostgreSQL transport tests are opt-in/configuration-separated; a passing default suite does not demonstrate the connected suite ran. The default summary for this report showed 209 passing tests; no fresh connected pass is inferred.

## Test architecture and interpretation

The repository includes unit tests for RAG chunking/fusion/query/filter/model contracts, schema parsing, prompt isolation, grounding, proposal decisions, billing guards, usage controls, metrics and configuration. API/database tests use fixtures and disposable PostgreSQL. Dedicated acceptance/recovery infrastructure lives in `backend/phase12_e2e/` and `backend/workflow_recovery_tests/`, with environment identity, ephemeral storage and model-lock guards. Frontend tests use Vitest, Testing Library and jsdom for transport, workflow and form interactions.

Concurrency and restart durability require real database/checkpoint boundaries. Existing tests and retained historical reports cover those areas, but they were not rerun here. The ordinary broad backend suite was deliberately not executed because legacy fixtures can create/drop schema. No browser E2E, real database CRUD, Qdrant/Elasticsearch integration, Docker build/start, load test, recovery drill, hosted workflow, vulnerability scan or live-provider generation was executed for this report.

Historical Stage 4 documents report connected, lifecycle, RAG and container checks and also retain an exploratory broad run with failures. They additionally state a full broad rerun was not completed. Those records are documented evidence, not fresh results, and cannot be combined with these isolated passes to claim every current integration is green.

## Representative validation cases

| Case | Expected behavior | Evidence boundary |
| --- | --- | --- |
| Unauthorized patient ID | Same not-found family as absent patient | patient_access.py and authorization tests; DB integration not rerun |
| Malformed generated JSON | Typed schema failure and bounded retries | llm/structured.py and offline tests |
| Unsupported citation | Reject/mark unsupported through local grounding | llm/citation_grounding.py; llm/grounding.py |
| Stale intake/proposal version | 409 concurrency failure without stale overwrite | service/repository version guards; connected race not rerun |
| Duplicate local action | Reuse unique logical execution; do not repeat successful side effect | workflow_action_service.py; connected advisory-lock case not rerun |
| Invoice overpayment | Reject under locked balance and DB check | billing_service.py; invoice.py; DB not connected |
| Oversized attachment | Reject bounded write and avoid complete partial object | file_storage.py and offline fixtures |
| Missing production secret | Settings/startup reject invalid deployment configuration | core/config.py and fresh offline settings tests |

## Test-file register

| Test source | Test functions / methods | Inspection |
| --- | --- | --- |
| backend/phase12_e2e/test_acceptance_guards.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_connected.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_lifecycle.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_p0_unit.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_security_ai.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_security_api.py | 25 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/phase12_e2e/test_security_surface.py | 16 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_compact_measurement_grounding.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_documentation_trust_boundary.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_instruction_grounding.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_instruction_workflow.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_knowledge_patient_boundary.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_knowledge_patient_remediation.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_multi_value_grounding.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_numeric_evidence_domain.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_parenthetical_grounding.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_signed_measurement_grounding.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/security_adversarial/test_temporal_grounding.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_appointment_contract.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_appointment_error_classification.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_appointments.py | 14 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_audit_events.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_audit_rollback.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_auth.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_auth_dummy_hash.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_billing.py | 28 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_billing_policy.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_citation_grounding.py | 15 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_claim_level_grounding.py | 19 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_documents.py | 20 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_acceptance.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_adversarial.py | 24 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_api.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_contract.py | 20 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_decision.py | 17 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_generation.py | 15 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_clinical_proposal_persistence.py | 23 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_counselling_sessions.py | 22 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_database_safety.py | 12 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_database_startup.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_db.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_document_revisions.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_documentation_agent.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_e2e_system_verification.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_encounters.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_aggregation.py | 21 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_citations.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_configuration.py | 46 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_current_baseline.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_dataset_expansion.py | 30 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_dimensions.py | 29 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_durability.py | 23 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_durable_integration.py | 20 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_integration.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_label_routing.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_live_llm.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_regression.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_regression_integrity.py | 35 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_reliability.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_replay.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_reporting.py | 34 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_retrieval.py | 37 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_safety_gate.py | 20 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_stability.py | 40 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_timeout_scope.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_unit.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_evaluation_version.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_fact_assertion.py | 44 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_health.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_idempotency.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_identity_normalization.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_intake_questioning.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_intake_records.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_intake_transfer_unit.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_jwt_configuration.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_jwt_validation.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_knowledge_agent_rag_integration.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_knowledge_retrieval_agent.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_latency_probe.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_llm_client.py | 18 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_llm_live.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_llm_observability.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_llm_unavailable.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mcp_audit.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mcp_authorization.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mcp_concurrency.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mcp_contracts.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mcp_langgraph.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_medication_records.py | 20 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mf06_evidence_candidate.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mf06_output_contract.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mf06_remediation.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_mf25_transport_integration.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_operational_observability.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_orchestration_concurrency.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_orchestration_durability.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_orchestration_unit.py | 14 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_orchestration_workflow.py | 22 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_password_policy.py | 21 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_audit_minimization.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_files.py | 16 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_history.py | 15 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_intake.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_intake_concurrency.py | 8 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_intake_persistence.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_intake_security.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_intake_state_machine.py | 12 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patient_matching.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_patients.py | 16 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_pre_visit_summary.py | 61 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_provider_credential_boundary.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_api.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_corpus.py | 2 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_golden.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_hybrid.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_integration.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rag_unit.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_rbac.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_records_retrieval_integration.py | 15 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_records_retrieval_unit.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_regeneration_policy.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_resource_budgets.py | 12 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_stage1_rag_credentials.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_stage1_reconciliation.py | 7 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_stage2_ephemeral_guards.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_stage4_configuration.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_stage4_observability.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_startup_cleanup.py | 1 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_telemetry_exception_chains.py | 10 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_traffic_controls.py | 29 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_traffic_integration.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_user_directory.py | 4 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_validation_redaction.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_action_authorization.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_action_concurrency.py | 3 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_action_integration.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_action_unit.py | 9 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_correlation.py | 6 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_integration.py | 5 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_phase6.py | 11 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_phase7.py | 15 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/tests/test_workflow_transaction_faults.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
| backend/workflow_recovery_tests/test_atomic_workflows.py | 13 | AST/docstrings inspected; execution membership governed by offline manifest |
