"""Encounter endpoints.

RBAC (Phase 2 plan, Section 8 confirmed decision): admins create encounters
and may view/list any of them; doctors may only view/act on encounters
where they are ``assigned_doctor_id`` (enforced in ``EncounterService``).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.access_audit import get_access_audit_service
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.orchestration import get_workflow_orchestration_service
from app.dependencies.rbac import require_admin, require_any_role
from app.dependencies.services import get_encounter_service, get_idempotency_service
from app.models.enums import AuditAction, EncounterStatus
from app.models.user import User
from app.schemas.encounter import EncounterCreate, EncounterPublic, EncounterStatusUpdate
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.workflow import WorkflowPublic
from app.services.access_audit_service import AccessAuditService
from app.services.encounter_service import EncounterService
from app.services.idempotency_service import IdempotencyService
from app.services.workflow_orchestration_service import WorkflowOrchestrationService

router = APIRouter(prefix="/encounters", tags=["encounters"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_encounter(
    payload: EncounterCreate,
    current_user: User = Depends(require_admin),
    encounter_service: EncounterService = Depends(get_encounter_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        encounter = encounter_service.create_encounter(payload, current_user=current_user)
        body = EncounterPublic.model_validate(encounter).model_dump(mode="json")
        return status.HTTP_201_CREATED, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/encounters",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("", response_model=Page[EncounterPublic])
def list_encounters(
    patient_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    status_filter: EncounterStatus | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    encounter_service: EncounterService = Depends(get_encounter_service),
) -> Page[EncounterPublic]:
    items, total = encounter_service.list_encounters(
        limit=pagination.limit,
        offset=pagination.offset,
        current_user=current_user,
        patient_id=patient_id,
        doctor_id=doctor_id,
        status=status_filter,
    )
    return Page(
        items=[EncounterPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{encounter_id}", response_model=EncounterPublic)
def get_encounter(
    encounter_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    encounter_service: EncounterService = Depends(get_encounter_service),
    access_audit: AccessAuditService = Depends(get_access_audit_service),
) -> EncounterPublic:
    encounter = encounter_service.get_scoped_encounter(encounter_id, current_user=current_user)
    access_audit.record_read(
        actor=current_user,
        action=AuditAction.ENCOUNTER_VIEWED,
        entity_type="encounter",
        entity_id=encounter.id,
        metadata={"patient_id": str(encounter.patient_id)},
    )
    return EncounterPublic.model_validate(encounter)


@router.get("/{encounter_id}/workflow", response_model=WorkflowPublic)
def get_encounter_workflow(
    encounter_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    orchestration_service: WorkflowOrchestrationService = Depends(
        get_workflow_orchestration_service
    ),
) -> WorkflowPublic:
    """Read the orchestration workflow belonging to this encounter.

    One encounter maps to exactly one workflow (the id is derived
    deterministically from the encounter id — see
    ``app.orchestration.identifiers``), so the encounter id is the natural
    lookup key for clients that hold an encounter, not a workflow id.
    404 covers "not started", "doesn't exist", and "not yours" alike.
    """

    return orchestration_service.get_workflow_for_encounter(encounter_id, current_user=current_user)


@router.patch("/{encounter_id}/status")
def update_encounter_status(
    encounter_id: uuid.UUID,
    payload: EncounterStatusUpdate,
    current_user: User = Depends(require_any_role),
    encounter_service: EncounterService = Depends(get_encounter_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        encounter = encounter_service.transition_status(
            encounter_id, payload.status, current_user=current_user
        )
        body = EncounterPublic.model_validate(encounter).model_dump(mode="json")
        return status.HTTP_200_OK, body

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"PATCH /api/v1/encounters/{encounter_id}/status",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: encounter_service.get_scoped_encounter(
            encounter_id, current_user=current_user
        ),
    )
