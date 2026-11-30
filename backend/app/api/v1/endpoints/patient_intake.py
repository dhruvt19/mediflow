"""Patient intake endpoints (Phase 11A).

RBAC follows the project's established patient-privacy model: **patient
identification and patient creation/update are administrative capabilities**
(same boundary as ``PatientService.create_patient`` / ``list_patients``).

The interview is a front-desk workflow, so **every route requires an admin**
(AUD-048). The interview routes used to accept any role, but a session can
only be started by an admin and is scoped to its creator, so those doctor
permissions could never be exercised - dead permission surface. Doctors
receive the interview's results through the visit (intake record, pre-visit
summary), not through these routes. The patient id a caller supplies is never
trusted without matching it against identity resolution.

Every mutation runs through ``IdempotencyService`` so the idempotency
placeholder, the domain mutation and the audit events commit - or roll back -
as one atomic unit. The service layer deliberately does not commit; without
this boundary the writes would be discarded by ``Session.close()``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.db import get_db
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_admin
from app.dependencies.services import get_idempotency_service, get_patient_intake_service
from app.models.user import User
from app.schemas.patient_intake import (
    Demographics,
    IntakeAnswerRequest,
    IntakeDeclineRequest,
    IntakeStartRequest,
    IntakeStateView,
    PatientHistory,
    PatientIdentifyRequest,
    PatientIdentifyResponse,
    PatientMatchResult,
    SymptomIntake,
    TransferIntakeToEncounterRequest,
    TransferIntakeToEncounterResponse,
)
from app.services.idempotency_service import IdempotencyService
from app.services.patient_history_service import (
    DEFAULT_ENCOUNTER_LIMIT,
    MAX_ENCOUNTER_LIMIT,
)
from app.services.patient_intake_service import PatientIntakeService

router = APIRouter(prefix="/patient-intake", tags=["patient-intake"])


@router.post("/identify", response_model=PatientIdentifyResponse)
def identify_patient(
    payload: PatientIdentifyRequest,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
) -> PatientIdentifyResponse:
    match: PatientMatchResult = intake_service.identify(payload.identity, current_user=current_user)
    return PatientIdentifyResponse(match=match)


@router.post("", status_code=status.HTTP_201_CREATED)
def start_intake(
    request: Request,
    payload: IntakeStartRequest,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.start_session(
            payload,
            current_user=current_user,
            # Reuses the existing request-scoped correlation id; no new tracing.
            correlation_id=getattr(request.state, "correlation_id", None),
        )
        return status.HTTP_201_CREATED, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/patient-intake",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.get("/{session_id}", response_model=IntakeStateView)
def get_intake_state(
    session_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
) -> IntakeStateView:
    return intake_service.get_state(session_id, current_user=current_user)


@router.post("/{session_id}/demographics", response_model=IntakeStateView)
def submit_demographics(
    session_id: uuid.UUID,
    payload: Demographics,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.collect_demographics(session_id, payload, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/demographics",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: require_admin(current_user),
    )


@router.post("/{session_id}/symptoms", response_model=IntakeStateView)
def submit_symptoms(
    session_id: uuid.UUID,
    payload: SymptomIntake,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.record_symptoms(session_id, payload, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/symptoms",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.post("/{session_id}/next-question", response_model=IntakeStateView)
def request_next_question(
    session_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.next_question(session_id, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/next-question",
        payload={"session_id": str(session_id)},
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.post("/{session_id}/answers", response_model=IntakeStateView)
def submit_answer(
    session_id: uuid.UUID,
    payload: IntakeAnswerRequest,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.submit_answer(session_id, payload.answer, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/answers",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.post("/{session_id}/decline", response_model=IntakeStateView)
def decline_question(
    session_id: uuid.UUID,
    payload: IntakeDeclineRequest,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.decline_question(
            session_id, payload.decline, current_user=current_user
        )
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/decline",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.get("/{session_id}/history", response_model=PatientHistory)
def get_patient_history(
    session_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    db: Session = Depends(get_db),
    encounter_limit: int = Query(default=DEFAULT_ENCOUNTER_LIMIT, ge=1, le=MAX_ENCOUNTER_LIMIT),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
) -> PatientHistory:
    """Bounded, provenance-bearing history.

    The bounds used are echoed on the response (``encounter_limit``,
    ``document_limit_per_encounter``, ``encounters_truncated``), so a caller can
    always tell a complete history from a bounded one.
    """

    history = intake_service.get_history(
        session_id,
        current_user=current_user,
        encounter_limit=encounter_limit,
        created_from=created_from,
        created_to=created_to,
    )
    # The service records the history access; without this commit the read was
    # never kept (AUD-007 follow-up). Same request-scoped session.
    db.commit()
    return history


@router.post(
    "/{session_id}/transfer-to-encounter",
    response_model=TransferIntakeToEncounterResponse,
)
def transfer_intake_to_encounter(
    session_id: uuid.UUID,
    payload: TransferIntakeToEncounterRequest,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Explicitly copy a completed interview into encounter intake.

    Completing the interview never creates an IntakeRecord. This request is
    the only supported transfer path.
    """

    def _operation() -> tuple[int, dict[str, Any]]:
        result = intake_service.transfer_to_encounter(
            session_id, payload.encounter_id, current_user=current_user
        )
        return status.HTTP_200_OK, result.model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/transfer-to-encounter",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.post("/{session_id}/complete", response_model=IntakeStateView)
def complete_intake(
    session_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.complete(session_id, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/complete",
        payload={"session_id": str(session_id)},
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )


@router.post("/{session_id}/abandon", response_model=IntakeStateView)
def abandon_intake(
    session_id: uuid.UUID,
    current_user: User = Depends(require_admin),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    def _operation() -> tuple[int, dict[str, Any]]:
        view = intake_service.abandon(session_id, current_user=current_user)
        return status.HTTP_200_OK, IntakeStateView.model_validate(view).model_dump(mode="json")

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/patient-intake/{session_id}/abandon",
        payload={"session_id": str(session_id)},
        operation=_operation,
        authorize=lambda: intake_service.get_state(session_id, current_user=current_user),
    )
