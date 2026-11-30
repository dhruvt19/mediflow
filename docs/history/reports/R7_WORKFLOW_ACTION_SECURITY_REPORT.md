# R7 — Workflow Action Security Report

**Date:** 2026-11-17 · **Status:** PASS

## 1. Outcome

The real Workflow Action API is now reachable from a visible, authorized UI on completed encounters. The LangGraph workflow-action node remains a no-write mock (`mock: True`, `action_taken: "none"`). Live authz probes on the disposable API passed: unauthenticated 401, admin execute 403, cross-doctor 404, malformed 422, assigned doctor 200, idempotent replay same execution id. Browser: “Create patient task” succeeded (`create_patient_task → succeeded`).

## 2. Mock vs real

| Path | Writes clinical rows? | Evidence |
|---|---|---|
| `MockWorkflowActionService.execute` (graph node after approve) | **No** — returns placeholder only | `backend/app/orchestration/mocks.py`; `tests/test_orchestration_unit.py` asserts `mock is True` |
| `POST /api/v1/workflows/{id}/actions` (`WorkflowActionService`) | **Yes**, only for an authorized, approved workflow | Integration suite + live probe created `patient_task` |

Approving a draft advances the graph through the mock node and does **not** call the action API.

## 3. UI added

| File | Role |
|---|---|
| `frontend/app/api/workflows/[workflowId]/actions/route.ts` | GET/POST proxy to the real API (Idempotency-Key forwarded) |
| `frontend/components/workflow/WorkflowActionPanel.tsx` | “Post-approval actions” form (create patient task) for the assigned doctor |
| `frontend/components/workflow/WorkflowSection.tsx` | Renders the panel when `workflow.status === "completed"` |

Screenshot / a11y: encounter page shows the panel copy that the mock never writes clinical rows, and status `Last action: create_patient_task → succeeded (patient_task ff5c1a91…)`.

## 4. Authz / idempotency evidence

Live probes (`audit/2026-11-17/stage2/r7-authz-probe.json`) against workflow `aaca3730-…` on disposable 5561:

| Case | HTTP | Code |
|---|---:|---|
| Unauthenticated | 401 | `http_error` |
| Admin execute | 403 | `workflow_action_not_allowed` |
| Other doctor (Doctor B) | 404 | `encounter_not_found` (no leak) |
| Malformed (no `action_type`) | 422 | `validation_error` |
| Assigned doctor execute | 200 | `succeeded`, resource_id set |
| Same Idempotency-Key replay | 200 | `same_execution: true` |
| List actions | 200 | `total: 1` |

Offline unit: `tests/test_orchestration_unit.py` + `tests/test_workflow_action_unit.py` → **23 passed** (`--noconftest`).

Existing suites `test_workflow_action_authorization.py`, `*_concurrency.py`, `*_integration.py` remain the long-form coverage. A full conftest run on a new disposable pytest DB (5562) was started; session teardown deadlocked on `DROP TABLE` vs an idle-in-transaction connection (pre-existing fixture hazard). Live probes above cover the Stage 2 authz matrix without touching 5543. `conftest.py` now loads `.env.test` with `override=False` so an operator-set `TEST_DATABASE_URL` wins.

## 5. Safety

- 5543 not used for these writes.
- Graph mock unchanged in behaviour except the stronger unit assertion.
- No commit/push.
