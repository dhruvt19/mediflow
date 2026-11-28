"""Counselling history endpoints.

RBAC: admins and doctors may record and read counselling sessions for a
patient they are authorized to see. Correcting an existing session is
narrower — only the clinician who recorded it, or an admin — and the service
decides that, not a route dependency, because it depends on the row.

Every list and read is scoped to one patient via a required ``patient_id``:
counselling history is only meaningful per patient, and a global listing would
need an authorization rule of its own.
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
from app.dependencies.services import (
    get_counselling_session_service,
    get_idempotency_service,
)
from app.models.enums import AuditAction, CounsellingCategory
from app.models.user import User
from app.schemas.counselling_session import (
    CounsellingSessionCreate,
    CounsellingSessionPublic,
    CounsellingSessionUpdate,
)
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.access_audit_service import AccessAuditService
from app.services.counselling_session_service import CounsellingSessionService
from app.services.idempotency_service import IdempotencyService

router = APIRouter(prefix="/counselling-sessions", tags=["counselling sessions"])


@router.post("", status_code=status.HTTP_201_CREATED)
def record_counselling_session(
    payload: CounsellingSessionCreate,
    current_user: User = Depends(require_any_role),
    counselling_service: CounsellingSessionService = Depends(get_counselling_session_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        counselling_session = counselling_service.record_session(payload, current_user=current_user)
        body = CounsellingSessionPublic.model_validate(counselling_session).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/counselling-sessions",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: counselling_service.authorize_patient(
            payload.patient_id, current_user=current_user
        ),
    )


@router.get("", response_model=Page[CounsellingSessionPublic])
def list_counselling_sessions(
    patient_id: uuid.UUID,
    category: CounsellingCategory | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    counselling_service: CounsellingSessionService = Depends(get_counselling_session_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> Page[CounsellingSessionPublic]:
    items, total = counselling_service.list_sessions(
        patient_id=patient_id,
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        category=category,
    )
    access_audit.record_list(
        actor=current_user,
        action=AuditAction.PATIENT_COUNSELLING_HISTORY_VIEWED,
        entity_type="patient",
        entity_id=patient_id,
        result_count=len(items),
    )
    return Page(
        items=[CounsellingSessionPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{session_id}", response_model=CounsellingSessionPublic)
def get_counselling_session(
    session_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    counselling_service: CounsellingSessionService = Depends(get_counselling_session_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> CounsellingSessionPublic:
    counselling_session = counselling_service.get_session(session_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.COUNSELLING_SESSION_VIEWED,
        entity_type="counselling_session",
        entity_id=counselling_session.id,
        metadata={"patient_id": str(counselling_session.patient_id)},
    )
    return CounsellingSessionPublic.model_validate(counselling_session)


@router.patch("/{session_id}")
def update_counselling_session(
    session_id: uuid.UUID,
    payload: CounsellingSessionUpdate,
    current_user: User = Depends(require_any_role),
    counselling_service: CounsellingSessionService = Depends(get_counselling_session_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        counselling_session = counselling_service.update_session(
            session_id, payload, current_user=current_user
        )
        body = CounsellingSessionPublic.model_validate(counselling_session).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/counselling-sessions/{session_id}",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: counselling_service.get_session(session_id, current_user=current_user),
    )
