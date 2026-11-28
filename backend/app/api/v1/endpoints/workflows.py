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
from typing import Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent, stored_replay
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.orchestration import get_workflow_orchestration_service
from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_idempotency_service
from app.models.user import User
from app.orchestration.state import ReviewDecision
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.workflow import (
    DocumentRevisionPublic,
    WorkflowPublic,
    WorkflowResumeRequest,
    WorkflowStartRequest,
)
from app.services.idempotency_service import IdempotencyService
from app.services.workflow_orchestration_service import WorkflowOrchestrationService

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.post("", status_code=status.HTTP_201_CREATED)
def start_workflow(
    payload: WorkflowStartRequest,
    request: Request,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Start a new Phase 3 workflow for an existing, authorized encounter.

    Reuses the existing Phase 2 ``Idempotency-Key`` mechanism (spec
    Section 32): retrying a start request with the same key returns the
    original response rather than starting a second, logically identical
    workflow.
    """

    endpoint = "POST /api/v1/workflows"
    body = payload.model_dump(mode="json")

    replay = stored_replay(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        payload=body,
        authorize=lambda: orchestration_service.authorize_encounter(
            payload.encounter_id, current_user=current_user
        ),
    )
    if replay is not None:
        return replay
    # AUD-026: the model calls happen here, with no transaction or lock held;
    # the idempotent transaction below only checks, checkpoints and records.
    prepared = orchestration_service.prepare_start(
        payload.encounter_id,
        current_user=current_user,
        correlation_id=request.state.correlation_id,
    )

    def _operation() -> tuple[int, dict[str, Any]]:
        workflow = orchestration_service.start_workflow(
            payload.encounter_id,
            current_user=current_user,
            correlation_id=request.state.correlation_id,
            prepared_state=prepared,
        )
        return status.HTTP_201_CREATED, workflow.model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        payload=body,
        operation=_operation,
        authorize=lambda: orchestration_service.authorize_encounter(
            payload.encounter_id, current_user=current_user
        ),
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


@router.get("/{workflow_id}/revisions", response_model=Page[DocumentRevisionPublic])
def list_workflow_revisions(
    workflow_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
) -> Page[DocumentRevisionPublic]:
    items, total = orchestration_service.list_revisions(
        workflow_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
    )
    return Page(
        items=items,
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.post("/{workflow_id}/resume")
def resume_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowResumeRequest,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Resume a workflow paused for human review.

    Approve and reject-to-terminate consume the LangGraph interrupt.
    Reject-to-regenerate does not: it regenerates in the application
    layer and leaves the interrupt in place. Concurrent resumes are
    serialized by the existing Postgres advisory lock. Optional
    ``Idempotency-Key`` replays an already-processed identical request.
    """

    endpoint = f"POST /api/v1/workflows/{workflow_id}/resume"
    body = payload.model_dump(
        mode="json",
        exclude=(
            {"expected_regeneration_attempt"}
            if "expected_regeneration_attempt" not in payload.model_fields_set
            else set()
        ),
    )

    prepared = None
    if payload.decision is ReviewDecision.REJECT and payload.regenerate:
        replay = stored_replay(
            idempotency_service,
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            payload=body,
            authorize=lambda: orchestration_service.authorize_resume(
                workflow_id,
                current_user=current_user,
                decision=payload.decision,
                regenerate=payload.regenerate,
            ),
        )
        if replay is not None:
            return replay
        # AUD-026: regenerate the draft before the transaction opens.
        prepared = orchestration_service.prepare_regeneration(
            workflow_id,
            current_user=current_user,
            rejection_reason=payload.rejection_reason or "",
        )

    def _operation() -> tuple[int, dict[str, Any]]:
        workflow = orchestration_service.resume_workflow(
            workflow_id,
            decision=payload.decision,
            rejection_reason=payload.rejection_reason,
            regenerate=payload.regenerate,
            expected_regeneration_attempt=payload.expected_regeneration_attempt,
            current_user=current_user,
            prepared_regeneration=prepared,
        )
        return status.HTTP_200_OK, workflow.model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        payload=body,
        operation=_operation,
        authorize=lambda: orchestration_service.authorize_resume(
            workflow_id,
            current_user=current_user,
            decision=payload.decision,
            regenerate=payload.regenerate,
        ),
    )


@router.post("/{workflow_id}/reconcile")
def reconcile_workflow(
    workflow_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Repair domain rows the workflow's checkpoint implies but are missing (BE-17).

    GET never writes; when it reports ``needs_reconciliation`` the client
    calls this. Idempotent by construction (a second call finds nothing to
    repair) and optionally by ``Idempotency-Key``.
    """

    def _operation() -> tuple[int, dict[str, Any]]:
        workflow = orchestration_service.reconcile_workflow(workflow_id, current_user=current_user)
        return status.HTTP_200_OK, workflow.model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/workflows/{workflow_id}/reconcile",
        payload={},
        operation=_operation,
        authorize=lambda: orchestration_service.get_workflow(
            workflow_id, current_user=current_user
        ),
    )
