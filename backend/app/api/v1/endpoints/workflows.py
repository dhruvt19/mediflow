"""Phase 3 workflow orchestration endpoints.

RBAC follows the same rule Phase 2 uses everywhere else (spec Section
25): a doctor may only start/view/resume a workflow for an encounter
assigned to them; an admin may operate on any encounter's workflow. This
is enforced entirely inside ``WorkflowOrchestrationService`` via
``EncounterService.get_scoped_encounter`` — these endpoints only declare
"any authenticated doctor or admin may call this", exactly like the
Phase 2 ``clinical_documents``/``encounters`` endpoints do.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.orchestration import get_workflow_orchestration_service
from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_idempotency_service
from app.models.user import User
from app.schemas.workflow import WorkflowPublic, WorkflowResumeRequest, WorkflowStartRequest
from app.services.idempotency_service import IdempotencyService
from app.services.workflow_orchestration_service import WorkflowOrchestrationService

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.post("", status_code=status.HTTP_201_CREATED)
def start_workflow(
    payload: WorkflowStartRequest,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
):
    """Start a new Phase 3 workflow for an existing, authorized encounter.

    Reuses the existing Phase 2 ``Idempotency-Key`` mechanism (spec
    Section 32): retrying a start request with the same key returns the
    original response rather than starting a second, logically identical
    workflow.
    """

    def _operation() -> tuple[int, dict]:
        workflow = orchestration_service.start_workflow(
            payload.encounter_id, current_user=current_user
        )
        return status.HTTP_201_CREATED, workflow.model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/workflows",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
    )


@router.get("/{workflow_id}", response_model=WorkflowPublic)
def get_workflow(
    workflow_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
) -> WorkflowPublic:
    return orchestration_service.get_workflow(workflow_id, current_user=current_user)


@router.post("/{workflow_id}/resume")
def resume_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowResumeRequest,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
):
    """Resume a workflow paused for human review with an APPROVE/REJECT
    decision.

    NOT wrapped in the HTTP idempotency mechanism (documented Phase 3
    decision, spec Section 32) — a *second*, genuinely different
    mechanism handles the concurrency risk here: a request-scoped
    Postgres advisory lock inside
    ``WorkflowOrchestrationService.resume_workflow`` (spec Sections 31,
    55). This was NOT assumed; a manual probe first proved that
    LangGraph's own checkpointer applies no such mutual exclusion by
    itself (see that method's module docstring for exactly what was
    observed), which is why the lock exists. The concurrent-resume test
    (``tests/test_orchestration_concurrency.py``) verifies the resulting
    behavior — exactly one of two simultaneous resume attempts succeeds,
    the other gets ``WorkflowNotResumableError`` (409) — against the real
    checkpointer.
    """

    workflow = orchestration_service.resume_workflow(
        workflow_id,
        decision=payload.decision,
        rejection_reason=payload.rejection_reason,
        current_user=current_user,
    )
    return workflow.model_dump(mode="json")
