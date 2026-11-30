# R13 — MCP, orchestration, durability, and billing

## Quality gate

PASS. Final pytest exit 0. JUnit `reports/stage3_mcp_orchestration_billing.xml`: 127 tests, 0 failures, 0 errors, 0 skipped, 88.709s.

The first two failing runs are still on disk. Test expectations were not weakened.

## Database

- Target checked before pytest: `127.0.0.1:5563/mediflow_stage3`
- Container: `mediflow-stage3-pytest-20261118`
- Label: `com.mediflow.purpose=stage3-pytest-disposable`
- Not used: port 5543, port 5560 (`mediflow_acceptance`), port 5561 (Stage 2 evidence)
- The password is only in the gitignored env file. It is not copied here.

## Command

From `backend`, with `TEST_DATABASE_URL` set in the process only:

```text
.\.venv\Scripts\python.exe -m pytest -q --tb=line --junitxml=c:\Users\USER\Downloads\Mediflow\reports\stage3_mcp_orchestration_billing.xml tests\test_mcp_authorization.py tests\test_mcp_contracts.py tests\test_mcp_concurrency.py tests\test_mcp_langgraph.py tests\test_mcp_audit.py tests\test_orchestration_unit.py tests\test_orchestration_workflow.py tests\test_orchestration_concurrency.py tests\test_orchestration_durability.py tests\test_billing.py tests\test_billing_policy.py tests\test_auth.py
```

`tests/test_auth.py` was included so the existing login tests ran on the same disposable database.

## Preserved failing runs

`reports/stage3_mcp_orchestration_billing_initial.xml`: 130 tests, 17 failures, 3 errors, 0 skipped, 529.639s, exit 1. Teardown then blocked in `DROP TABLE proposal_decisions` until leftover backends on this database were terminated.

`reports/stage3_mcp_orchestration_billing_before_connection_fix.xml`: 127 tests, 17 failures, 0 errors, 0 skipped, 72.885s, exit 1. The teardown errors were gone. The 17 assertion failures remained. All 17 were workflow start: 16 in `tests/test_orchestration_workflow.py` and `test_process_restart_durability_survives_full_runtime_teardown_and_rebuild`.

## What was fixed

Graph nodes read the caller's open session through `app.db.graph_session`. A second SQLAlchemy session on the request connection was what made `intake_node` and records retrieval fail. Checkpoints stay on the process pool, so a rebuilt runtime can read them after the request returns. When `GraphRuntime.start` raises, it deletes that new checkpoint thread. Domain rows still roll back with the request, and a denied provider does not leave a checkpoint behind.

## What the final run covered

MCP authorization, contracts, concurrency, LangGraph, and audit. Orchestration unit, workflow, concurrency, and restart durability. Billing and billing policy. `test_auth.py`.
