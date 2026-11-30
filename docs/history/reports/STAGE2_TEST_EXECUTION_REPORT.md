# Stage 2 Test Execution Report

**Date:** 2026-11-17

## Executed

| Suite | Command / method | Result |
|---|---|---|
| R9 offline selection | B4-equivalent + `test_claim_level_grounding.py` | **1331 passed**, 0 failed (`r9-offline-after.xml`) |
| R9 before | New tests only | 13 failed / 18 (reproduced defect) |
| Acceptance guards | `-p phase12_e2e.fixtures` | 14 passed |
| R5 startup unit | `test_database_startup.py` (+ observability) | 24 passed |
| R5 live | health/ready up/down/startup refuse | PASS (see R5 report) |
| R10 retrieve | CLI hybrid/semantic/lexical + ID lookups | PASS |
| R6 API E2E | `r6_api_e2e.py` Fake LLM | login→…→finalize all 200/201 |
| R6 browser | Login, encounter, finalized document, screenshots | PASS |
| R7 unit | orchestration + workflow_action unit | 23 passed |
| R7 live authz | `r7_authz_probe.py` | 401/403/404/422/200/replay PASS |
| R7 browser UI | Create patient task succeeded | PASS |
| R8 unit | `test_intake_transfer_unit.py` | 4 passed |
| 5543 fingerprint | read-only | MD5 `15f767d0…`, DML counters 0 |

## Not completed / blocked

| Suite | Status | Reason |
|---|---|---|
| Full conftest pytest on 5562 | BLOCKED | Session teardown deadlock (`DROP TABLE` vs idle-in-transaction) |
| Live LLM documentation draft | NOT TESTED | No spend approval; Fake LLM used instead |
| Frontend Vitest full suite | NOT TESTED this pass | Out of critical path; Next 16.4.6 already Stage 1 |
| Full R8 interview browser transfer | NOT TESTED | Multi-step admin interview; unit + API implemented |

## Fabrication rule

No result above is claimed without a command or live probe that was run in this Stage 2 session (or artifacts under `audit/2026-11-17/stage2/`).
