# Stage 3 remediation tracker

| ID | Item | Status | Notes |
|---|---|---|---|
| R11 | Dummy-hash verification for unknown emails | Done | `password.py`, `auth_service.py`, `tests/test_auth_dummy_hash.py`. 75 related tests passed |
| R12-A | Format `rebuild_synthetic.py` | Done | `ruff format --check` exit 0 |
| R12-B | One status badge module | Done | Legacy component deleted. Nine pages import `@/components/ui/StatusBadge` |
| R12-C | Frontend typecheck | Open, out of the badge diff | `PatientIntakeWorkflow.tsx` and `WorkflowActionPanel.tsx` |
| R13-A | Run MCP, orchestration, durability, billing on a disposable DB | Done | 5563, not 5543/5560/5561 |
| R13-B | Keep the first failing JUnit | Done | `reports/stage3_mcp_orchestration_billing_initial.xml` and `reports/stage3_mcp_orchestration_billing_before_connection_fix.xml` |
| R13-C | Pytest `drop_all` hang | Done for this disposable DB | Terminate other backends in the test fixture before `drop_all` |
| R13-D | Workflow start returns 500 | Done | Nodes read the request session through a context variable. Checkpoints stay on the process pool. Final R13 run: 127 passed, exit 0 |
| R13-E | Failed start must not leave a checkpoint | Done | `GraphRuntime.start` deletes that new thread when invoke raises. `test_traffic_provider_denial_rolls_back_real_graph_checkpoints` passed in the full regression suite |
| R14-A | Prove port 5560 is the acceptance container | Done | Name, bind `127.0.0.1:5560`, purpose `guarded-acceptance` |
| R14-B | Connected suite scripts the production prompt version | Done | Harness and assertion use `documentation_draft.v2` / `documentation_revision.v2` |
| R14-C | Regression fixture and traffic default | Done | Non-acceptance URLs call the real `GraphRuntime.create`. Acceptance env without `TRAFFIC_CONTROLS_ENABLED` sets it to false for that process. LLM mock accepts `timeout` |
| R14-D | Unfiltered guarded suites on the final code | Done | `audit/2026-11-18/stage3/acceptance-complete`. Connected, security, regression, and lifecycle exit 0. `suite_result` accepted each |
| R14-E | First failing acceptance run | Preserved | `audit/2026-11-18/stage3/acceptance`. Not overwritten. The stock summarizer still reads `audit/2026-11-02/acceptance` and is not this run |
| R15 | Live model benchmarks | Not in this stage | Not run |

No test assertion was removed or skipped to hide a failure. The single regression skip is the existing live-provider test.
