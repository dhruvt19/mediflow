"""Pre-visit summary endpoints (Phase 11B).

Thin: parse, authorize, delegate, map typed errors. All business logic lives
in ``PreVisitSummaryService``.

Authorization follows the established MediFlow boundary - admin, or a doctor
with a documented care relationship - and is applied **before** any retrieval.
Unauthorized and nonexistent resources return the same 404, so summary and
patient ids cannot be enumerated.

``POST`` runs through ``IdempotencyService``, which owns the commit: a retried
request can never produce two summaries, and a failed generation leaves no
partial row.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status

from app.api.v1.idempotency_helper import run_idempotent
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_any_role
from app.dependencies.services import (
    get_idempotency_service,
    get_patient_intake_service,
    get_pre_visit_summary_service,
)
from app.models.user import User
from app.schemas.pagination import Page, pagination_params
from app.schemas.patient_intake import IntakeStateView
from app.schemas.pre_visit_summary import PreVisitSummary, PreVisitSummaryRequest
from app.services.idempotency_service import IdempotencyService
from app.services.patient_intake_service import PatientIntakeService
from app.services.pre_visit_summary_service import PreVisitSummaryService

router = APIRouter(prefix="/pre-visit-summaries", tags=["pre-visit-summaries"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_pre_visit_summary(
    request: Request,
    payload: PreVisitSummaryRequest,
    current_user: User = Depends(require_any_role),
    summary_service: PreVisitSummaryService = Depends(get_pre_visit_summary_service),
    intake_service: PatientIntakeService = Depends(get_patient_intake_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
):
    """Generate one pre-visit summary.

    When the caller names an intake session its state is used **read-only** to
    derive information gaps (which fields were asked, declined or unavailable).
    """

    known, asked, declines = _intake_context(payload, intake_service, current_user)

    def _operation() -> tuple[int, dict]:
        summary = summary_service.generate(
            payload,
            current_user=current_user,
            correlation_id=getattr(request.state, "correlation_id", None),
            known_information=known,
            asked=asked,
            declines=declines,
        )
        return (
            status.HTTP_201_CREATED,
            PreVisitSummary.model_validate(summary).model_dump(mode="json"),
        )

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/pre-visit-summaries",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: summary_service.authorize_patient(
            payload.patient_id, current_user=current_user
        ),
    )


def _intake_context(
    payload: PreVisitSummaryRequest,
    intake_service: PatientIntakeService,
    current_user: User,
) -> tuple[dict[str, object], tuple[str, ...], tuple[dict[str, object], ...]]:
    session_id = getattr(payload, "intake_session_id", None)
    if session_id is None:
        return {}, (), ()
    view: IntakeStateView = intake_service.get_state(session_id, current_user=current_user)
    asked = tuple(item.targets_field for item in view.state.questions_asked)
    declines = tuple(
        {"targets_field": item.targets_field, "reason": item.reason}
        for item in view.state.skipped_questions
    )
    return dict(view.state.known_information), asked, declines


@router.get("/{summary_id}", response_model=PreVisitSummary)
def get_pre_visit_summary(
    summary_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    summary_service: PreVisitSummaryService = Depends(get_pre_visit_summary_service),
) -> PreVisitSummary:
    return summary_service.get_summary(summary_id, current_user=current_user)


@router.get("", response_model=Page[PreVisitSummary])
def list_pre_visit_summaries(
    patient_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    summary_service: PreVisitSummaryService = Depends(get_pre_visit_summary_service),
    paging=Depends(pagination_params),
) -> Page[PreVisitSummary]:
    items, total = summary_service.list_summaries(
        patient_id, current_user=current_user, limit=paging.limit, offset=paging.offset
    )
    return Page[PreVisitSummary](items=items, total=total, limit=paging.limit, offset=paging.offset)
