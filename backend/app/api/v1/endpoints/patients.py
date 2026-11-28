"""Patient endpoints.

RBAC (Phase 2 plan): admins manage patients (create/update/list/search);
doctors have read-only access scoped to patients they share an assigned
encounter with (enforced in ``PatientService``, not here).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.access_audit import get_access_audit_service
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_idempotency_service, get_patient_service
from app.models.enums import AuditAction
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.patient import (
    PatientCreate,
    PatientName,
    PatientNameList,
    PatientPublic,
    PatientUpdate,
)
from app.services.access_audit_service import AccessAuditService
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
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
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


@router.get("/names", response_model=PatientNameList)
def list_patient_names(
    ids: list[uuid.UUID] = Query(min_length=1, max_length=100),
    current_user: User = Depends(require_any_role),
    patient_service: PatientService = Depends(get_patient_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> PatientNameList:
    """Names for the rows of one page, in one request (AUD-044).

    Returns only patients the caller may read; unknown and out-of-scope ids
    are silently absent. Each patient shown is access-audited, as a per-row
    ``GET /patients/{id}`` was, but in one batched insert.
    """

    patients = patient_service.lookup_names(ids, current_user=current_user)
    access_audit.record_reads(
        actor=current_user,
        action=AuditAction.PATIENT_VIEWED,
        entity_type="patient",
        entity_ids=[patient.id for patient in patients],
    )
    return PatientNameList(items=[PatientName.model_validate(patient) for patient in patients])


@router.get("/{patient_id}", response_model=PatientPublic)
def get_patient(
    patient_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    patient_service: PatientService = Depends(get_patient_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> PatientPublic:
    patient = patient_service.get_patient(patient_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.PATIENT_VIEWED,
        entity_type="patient",
        entity_id=patient.id,
    )
    return PatientPublic.model_validate(patient)


@router.patch("/{patient_id}")
def update_patient(
    patient_id: uuid.UUID,
    payload: PatientUpdate,
    current_user: User = Depends(require_admin),
    patient_service: PatientService = Depends(get_patient_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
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
