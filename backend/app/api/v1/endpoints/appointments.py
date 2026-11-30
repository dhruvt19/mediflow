"""Appointment endpoints.

RBAC (Phase 2 plan): admins manage appointments (create/cancel/complete);
doctors have read-only access scoped to their own appointments.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_appointment_service, get_idempotency_service
from app.models.user import User
from app.schemas.appointment import AppointmentCreate, AppointmentPublic, AppointmentStatusUpdate
from app.schemas.common import ErrorResponse
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.appointment_service import AppointmentService
from app.services.idempotency_service import IdempotencyService

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AppointmentPublic,
    responses={
        409: {
            "model": ErrorResponse,
            "description": (
                "appointment_overlap: terminal conflict with a scheduled appointment. "
                "Idempotency conflicts retain their existing distinct error codes."
            ),
        },
        503: {
            "model": ErrorResponse,
            "description": (
                "transaction_retryable: the appointment transaction was rolled back. "
                "The caller may explicitly resubmit the same payload in a fresh "
                "transaction, preserving the same Idempotency-Key when supplied. "
                "The server does not automatically retry."
            ),
        },
    },
)
def create_appointment(
    payload: AppointmentCreate,
    current_user: User = Depends(require_admin),
    appointment_service: AppointmentService = Depends(get_appointment_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        appointment = appointment_service.create_appointment(payload, current_user=current_user)
        body = AppointmentPublic.model_validate(appointment).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/appointments",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("", response_model=Page[AppointmentPublic])
def list_appointments(
    doctor_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    appointment_service: AppointmentService = Depends(get_appointment_service),
) -> Page[AppointmentPublic]:
    items, total = appointment_service.list_appointments(
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        doctor_id=doctor_id,
        patient_id=patient_id,
    )
    return Page(
        items=[AppointmentPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{appointment_id}", response_model=AppointmentPublic)
def get_appointment(
    appointment_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    appointment_service: AppointmentService = Depends(get_appointment_service),
) -> AppointmentPublic:
    appointment = appointment_service.get_appointment(appointment_id, current_user=current_user)
    return AppointmentPublic.model_validate(appointment)


@router.patch("/{appointment_id}/status")
def update_appointment_status(
    appointment_id: uuid.UUID,
    payload: AppointmentStatusUpdate,
    current_user: User = Depends(require_admin),
    appointment_service: AppointmentService = Depends(get_appointment_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        appointment = appointment_service.transition_status(
            appointment_id, payload.status, current_user=current_user
        )
        body = AppointmentPublic.model_validate(appointment).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/appointments/{appointment_id}/status",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )
