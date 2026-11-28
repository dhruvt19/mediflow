"""Medication history endpoints.

RBAC: admins and doctors may read and write a patient's medication history.
The *patient-scoped* boundary — which patient this caller may touch at all —
is enforced by the service (``app.services.patient_access``), not here: an
endpoint dependency can decide a role, but only the service can decide a
relationship.

Every list and read is scoped to one patient via a required ``patient_id``.
Medication history is only meaningful per patient, and a global "all
medications" listing would need a separate authorization rule of its own.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.access_audit import get_access_audit_service
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_idempotency_service, get_medication_service
from app.models.enums import AuditAction, MedicationStatus
from app.models.user import User
from app.schemas.medication_record import (
    MedicationRecordCreate,
    MedicationRecordPublic,
    MedicationRecordUpdate,
)
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.access_audit_service import AccessAuditService
from app.services.idempotency_service import IdempotencyService
from app.services.medication_record_service import MedicationService

router = APIRouter(prefix="/medication-records", tags=["medication records"])


@router.post("", status_code=status.HTTP_201_CREATED)
def record_medication(
    payload: MedicationRecordCreate,
    current_user: User = Depends(require_any_role),
    medication_service: MedicationService = Depends(get_medication_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        record = medication_service.record_medication(payload, current_user=current_user)
        body = MedicationRecordPublic.model_validate(record).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/medication-records",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: medication_service.authorize_patient(
            payload.patient_id, current_user=current_user
        ),
    )


@router.get("", response_model=Page[MedicationRecordPublic])
def list_medications(
    patient_id: uuid.UUID,
    medication_status: MedicationStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    medication_service: MedicationService = Depends(get_medication_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> Page[MedicationRecordPublic]:
    items, total = medication_service.list_medications(
        patient_id=patient_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        status=medication_status,
    )
    access_audit.record_list(
        actor=current_user,
        action=AuditAction.PATIENT_MEDICATION_HISTORY_VIEWED,
        entity_type="patient",
        entity_id=patient_id,
        result_count=len(items),
    )
    return Page(
        items=[MedicationRecordPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{record_id}", response_model=MedicationRecordPublic)
def get_medication(
    record_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    medication_service: MedicationService = Depends(get_medication_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> MedicationRecordPublic:
    record = medication_service.get_medication(record_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.MEDICATION_RECORD_VIEWED,
        entity_type="medication_record",
        entity_id=record.id,
        metadata={"patient_id": str(record.patient_id)},
    )
    return MedicationRecordPublic.model_validate(record)


@router.patch("/{record_id}")
def update_medication(
    record_id: uuid.UUID,
    payload: MedicationRecordUpdate,
    current_user: User = Depends(require_any_role),
    medication_service: MedicationService = Depends(get_medication_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        record = medication_service.update_medication(record_id, payload, current_user=current_user)
        body = MedicationRecordPublic.model_validate(record).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/medication-records/{record_id}",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: medication_service.get_medication(record_id, current_user=current_user),
    )
