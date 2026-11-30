"""Manual intake record endpoints, nested under an encounter.

RBAC (Phase 2 plan): admins record/edit intake; both admins and the
assigned doctor may read it (scoping enforced in ``IntakeService`` via
``EncounterService.get_scoped_encounter``).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.access_audit import get_access_audit_service
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_idempotency_service, get_intake_service
from app.models.enums import AuditAction
from app.models.user import User
from app.schemas.intake_record import IntakeRecordCreate, IntakeRecordPublic, IntakeRecordUpdate
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.access_audit_service import AccessAuditService
from app.services.idempotency_service import IdempotencyService
from app.services.intake_service import IntakeService

router = APIRouter(prefix="/encounters/{encounter_id}/intake-records", tags=["intake-records"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_intake_record(
    encounter_id: uuid.UUID,
    payload: IntakeRecordCreate,
    current_user: User = Depends(require_admin),
    intake_service: IntakeService = Depends(get_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        record = intake_service.create_intake_record(
            encounter_id, payload, current_user=current_user
        )
        body = IntakeRecordPublic.model_validate(record).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/encounters/{encounter_id}/intake-records",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("", response_model=Page[IntakeRecordPublic])
def list_intake_records(
    encounter_id: uuid.UUID,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    intake_service: IntakeService = Depends(get_intake_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> Page[IntakeRecordPublic]:
    items, total = intake_service.list_intake_records(
        encounter_id, limit=pagination.limit, offset=pagination.offset, current_user=current_user
    )
    access_audit.record_list(
        actor=current_user,
        action=AuditAction.ENCOUNTER_INTAKE_RECORDS_LISTED,
        entity_type="encounter",
        entity_id=encounter_id,
        result_count=len(items),
    )
    return Page(
        items=[IntakeRecordPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{intake_id}", response_model=IntakeRecordPublic)
def get_intake_record(
    encounter_id: uuid.UUID,
    intake_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    intake_service: IntakeService = Depends(get_intake_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> IntakeRecordPublic:
    record = intake_service.get_intake_record(encounter_id, intake_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.INTAKE_RECORD_VIEWED,
        entity_type="intake_record",
        entity_id=record.id,
        metadata={"encounter_id": str(record.encounter_id)},
    )
    return IntakeRecordPublic.model_validate(record)


@router.patch("/{intake_id}")
def update_intake_record(
    encounter_id: uuid.UUID,
    intake_id: uuid.UUID,
    payload: IntakeRecordUpdate,
    current_user: User = Depends(require_admin),
    intake_service: IntakeService = Depends(get_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        record = intake_service.update_intake_record(
            encounter_id, intake_id, payload, current_user=current_user
        )
        body = IntakeRecordPublic.model_validate(record).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/encounters/{encounter_id}/intake-records/{intake_id}",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )
