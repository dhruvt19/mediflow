"""Read API for patient tasks created by the workflow action engine."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_patient_task_service
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.patient_task import PatientTaskPublic
from app.services.patient_task_service import PatientTaskService

router = APIRouter(prefix="/patient-tasks", tags=["patient-tasks"])


@router.get("", response_model=Page[PatientTaskPublic])
def list_patient_tasks(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    task_service: PatientTaskService = Depends(get_patient_task_service),
) -> Page[PatientTaskPublic]:
    items, total = task_service.list_tasks(
        limit=pagination.limit, offset=pagination.offset, current_user=current_user
    )
    return Page(
        items=[PatientTaskPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{task_id}", response_model=PatientTaskPublic)
def get_patient_task(
    task_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    task_service: PatientTaskService = Depends(get_patient_task_service),
) -> PatientTaskPublic:
    task = task_service.get_task(task_id, current_user=current_user)
    return PatientTaskPublic.model_validate(task)
