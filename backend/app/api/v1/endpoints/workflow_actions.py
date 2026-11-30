"""Explicit workflow action endpoints.

Executing an action is a separate request from approving a workflow. The
LangGraph workflow-action node stays a mock. This route blocks until the
handler finishes. A domain failure such as an appointment overlap is
returned as HTTP 200 with ``status: failed`` so it is distinct from a
request that was rejected before execution.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.orchestration import get_workflow_action_service
from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_idempotency_service
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.workflow_action import (
    WorkflowActionExecuteRequest,
    WorkflowActionExecutionPublic,
    execution_public,
)
from app.services.idempotency_service import IdempotencyService
from app.services.workflow_action_service import WorkflowActionService

router = APIRouter(prefix="/workflows", tags=["workflow-actions"])


@router.post("/{workflow_id}/actions")
def execute_workflow_action(
    workflow_id: uuid.UUID,
    payload: WorkflowActionExecuteRequest,
    current_user: User = Depends(require_any_role),
    action_service: WorkflowActionService = Depends(get_workflow_action_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        execution = action_service.execute(workflow_id, payload, current_user=current_user)
        return status.HTTP_200_OK, execution_public(execution).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/workflows/{workflow_id}/actions",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: action_service.authorize_execution(
            workflow_id, current_user=current_user
        ),
    )


@router.get("/{workflow_id}/actions", response_model=Page[WorkflowActionExecutionPublic])
def list_workflow_actions(
    workflow_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    action_service: WorkflowActionService = Depends(get_workflow_action_service),
) -> Page[WorkflowActionExecutionPublic]:
    items, total = action_service.list_executions(
        workflow_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
    )
    return Page(
        items=[execution_public(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )
