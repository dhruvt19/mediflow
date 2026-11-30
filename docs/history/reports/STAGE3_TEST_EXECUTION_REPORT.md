# Stage 3 test execution

Commands were run from `backend` unless noted. Exit codes are the process exit codes.

## R11

```text
.\.venv\Scripts\python.exe -m pytest --noconftest -p no:cacheprovider -q tests\test_auth_dummy_hash.py tests\test_password_policy.py --tb=short
```

Exit 0. 75 passed, 25.69s. No database.

## R12

```text
.\.venv\Scripts\ruff.exe format --check phase12_e2e\rebuild_synthetic.py
.\.venv\Scripts\ruff.exe check .
```

Format check exit 0 after formatting. `ruff check` exit 0.

```text
npm run type-check
```

Run in `frontend`. Exit 2. Two errors in `PatientIntakeWorkflow.tsx` and `WorkflowActionPanel.tsx`. Neither file was part of the badge edit.

## R13

Disposable target `127.0.0.1:5563/mediflow_stage3`.

First pytest of the MCP, orchestration, durability, billing, and auth modules:

- Exit 1
- JUnit `reports/stage3_mcp_orchestration_billing_initial.xml`
- 130 tests, 17 failures, 3 errors, 0 skipped, 529.639s

Second pytest, after the teardown fix:

- Exit 1
- Preserved as `reports/stage3_mcp_orchestration_billing_before_connection_fix.xml`
- 127 tests, 17 failures, 0 errors, 0 skipped, 72.885s

Final pytest, after graph nodes were bound to the request session and checkpoints stayed on the pool, then again after a failed start deletes that new thread:

- Exit 0
- JUnit `reports/stage3_mcp_orchestration_billing.xml`
- 127 tests, 0 failures, 0 errors, 0 skipped, 88.709s

## R14

Identity guard passed. Container `mediflow-acceptance-20261102` was already running, purpose `guarded-acceptance`, bind `127.0.0.1:5560`. It was not recreated and its volume was not reset.

First unfiltered run, preserved at `audit/2026-11-18/stage3/acceptance`:

| Suite | Exit | Counts |
|---|---|---|
| connected | 1 | 3 failed, 25 passed, 102.80s |
| security | 0 | 215 passed, 265.73s |
| regression | 1 | 13 failed, 2572 passed, 1 skipped, 1199.38s |
| lifecycle | 0 | 23 passed, 18.39s |

Final unfiltered run, no `--match`, evidence `audit/2026-11-18/stage3/acceptance-complete`:

| Suite | Exit | Counts |
|---|---|---|
| connected | 0 | 28 passed, 142.39s |
| regression | 0 | 2585 passed, 1 skipped, 1100.79s |
| security | 0 | 215 passed, 438.28s |
| lifecycle | 0 | 23 passed, 26.64s |

`suite_result` on that directory accepted all four. The regression skip is `test_live_openai_compatible_knowledge_query`.

`python -m phase12_e2e.summarize_acceptance` still reads only `audit/2026-11-02/acceptance`. That historical command is not this run.

A `--match` run of `test_traffic_provider_denial_rolls_back_real_graph_checkpoints` passed as a diagnosis. It is not the acceptance claim. The full regression suite above is the claim.

## Regression matrix

| Check | Status |
|---|---|
| Valid login and unknown-email rejection (unit, dummy hash) | PASS |
| Incorrect password and inactive user | PASS |
| Dummy-hash execution | PASS |
| Generic auth errors | PASS |
| Ruff format of `rebuild_synthetic.py` | PASS |
| Ruff check | PASS |
| Frontend typecheck | FAIL (two pre-existing files, not the badge) |
| MCP tool tests on 5563 | PASS |
| Workflow start / durability on 5563 | PASS |
| Billing tests on 5563 | PASS |
| Disposable database identity 5563 | PASS |
| Protected port 5543 unused | PASS |
| Port 5560 ownership | PASS |
| Guarded acceptance, all four suites | PASS |
| Live model / R15 | NOT TESTED |
