"""Patient endpoints.

RBAC (Phase 2 plan): admins manage patients (create/update/list/search);
doctors have read-only access scoped to patients they share an assigned
encounter with (enforced in ``PatientService``, not here).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_idempotency_service, get_patient_service
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.patient import PatientCreate, PatientPublic, PatientUpdate
from app.services.idempotency_service import IdempotencyService
from app.services.patient_service import PatientService

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_patient(
    payload: PatientCreate,
    current_user: User = Depends(require_admin),
    patient_service: PatientService = Depends(get_patient_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
):
    def _operation() -> tuple[int, dict]:
        patient = patient_service.create_patient(payload, current_user=current_user)
        body = PatientPublic.model_validate(patient).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/patients",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("", response_model=Page[PatientPublic])
def list_patients(  # require_admin guard, unread  # pylint: disable=unused-argument
    search: str | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_admin),
    patient_service: PatientService = Depends(get_patient_service),
) -> Page[PatientPublic]:
    items, total = patient_service.list_patients(
        limit=pagination.limit, offset=pagination.offset, search=search
    )
    return Page(
        items=[PatientPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{patient_id}", response_model=PatientPublic)
def get_patient(
    patient_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    patient_service: PatientService = Depends(get_patient_service),
) -> PatientPublic:
    patient = patient_service.get_patient(patient_id, current_user=current_user)
    return PatientPublic.model_validate(patient)


@router.patch("/{patient_id}")
def update_patient(
    patient_id: uuid.UUID,
    payload: PatientUpdate,
    current_user: User = Depends(require_admin),
    patient_service: PatientService = Depends(get_patient_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
):
    def _operation() -> tuple[int, dict]:
        patient = patient_service.update_patient(patient_id, payload, current_user=current_user)
        body = PatientPublic.model_validate(patient).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/patients/{patient_id}",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )
