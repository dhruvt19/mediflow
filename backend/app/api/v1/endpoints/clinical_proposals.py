"""Clinical proposal endpoints (Phase 11C-4).

Thin: parse, authorize (in the service), delegate, map typed errors.

There is deliberately **no** PATCH/PUT/DELETE and no direct status-mutation
route. The only state-changing operation is an explicit clinician decision,
and it runs through ``IdempotencyService`` so a retried request cannot create
two decision events, two audit events or two state transitions.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse

from app.api.v1.idempotency_helper import run_idempotent
from app.core.exceptions import ProposalOutputRejectedError
from app.dependencies.idempotency import get_idempotency_key
from app.dependencies.rbac import require_any_role
from app.dependencies.services import (
    get_clinical_proposal_decision_service,
    get_clinical_proposal_service,
    get_idempotency_service,
)
from app.models.user import User
from app.schemas.clinical_proposal import (
    ClinicalProposal,
    ClinicalProposalGenerateRequest,
    ProposalDecision,
    ProposalDecisionRequest,
    ProposalDecisionResponse,
)
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.clinical_proposal_decision_service import ClinicalProposalDecisionService
from app.services.clinical_proposal_service import (
    ClinicalProposalService,
    ProposalGenerationError,
)
from app.services.idempotency_service import IdempotencyService
from app.services.proposal_validation import ProposalSafetyError

router = APIRouter(prefix="/clinical-proposals", tags=["clinical-proposals"])


@router.post("", status_code=status.HTTP_201_CREATED)
def generate_proposals(
    request: Request,
    payload: ClinicalProposalGenerateRequest,
    current_user: User = Depends(require_any_role),
    generation_service: ClinicalProposalService = Depends(get_clinical_proposal_service),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Generate workflow/review proposals for one patient.

    The LLM is an untrusted advisor: its output is parsed, validated and
    grounded by application code before anything is persisted, and a safety
    violation fails the whole generation. Nothing here can mutate patient,
    encounter or clinical-document state.
    """

    def _operation() -> tuple[int, dict[str, Any]]:
        try:
            proposals = generation_service.generate_proposals(
                payload.patient_id,
                current_user=current_user,
                encounter_id=payload.encounter_id,
                correlation_id=getattr(request.state, "correlation_id", None),
                encounter_limit=payload.encounter_limit,
            )
        except (ProposalSafetyError, ProposalGenerationError) as exc:
            # AUD-042: unsafe or malformed model output used to surface as HTTP 500.
            # Nothing is persisted: the exception still rolls the transaction back.
            raise ProposalOutputRejectedError() from exc
        return (
            status.HTTP_201_CREATED,
            {
                "items": [
                    ClinicalProposal.model_validate(item).model_dump(mode="json")
                    for item in proposals
                ],
                "total": len(proposals),
            },
        )

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint="POST /api/v1/clinical-proposals",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: generation_service.authorize_patient(
            payload.patient_id, current_user=current_user
        ),
    )


@router.post("/{proposal_id}/decision", response_model=ProposalDecisionResponse)
def decide_on_proposal(
    request: Request,
    proposal_id: uuid.UUID,
    payload: ProposalDecisionRequest,
    current_user: User = Depends(require_any_role),
    decision_service: ClinicalProposalDecisionService = Depends(
        get_clinical_proposal_decision_service
    ),
    idempotency_service: IdempotencyService = Depends(get_idempotency_service),
    idempotency_key: str | None = Depends(get_idempotency_key),
) -> JSONResponse:
    """Record one clinician decision on one proposal version."""

    def _operation() -> tuple[int, dict[str, Any]]:
        result = decision_service.decide(
            proposal_id,
            payload,
            current_user=current_user,
            correlation_id=getattr(request.state, "correlation_id", None),
        )
        return (
            status.HTTP_200_OK,
            ProposalDecisionResponse.model_validate(result).model_dump(mode="json"),
        )

    return run_idempotent(
        idempotency_service,
        idempotency_key=idempotency_key,
        endpoint=f"POST /api/v1/clinical-proposals/{proposal_id}/decision",
        payload=payload.model_dump(mode="json"),
        operation=_operation,
        authorize=lambda: decision_service.get_proposal(proposal_id, current_user=current_user),
    )


@router.get("/{proposal_id}", response_model=ClinicalProposal)
def get_proposal(
    proposal_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    decision_service: ClinicalProposalDecisionService = Depends(
        get_clinical_proposal_decision_service
    ),
) -> ClinicalProposal:
    return decision_service.get_proposal(proposal_id, current_user=current_user)


@router.get("/{proposal_id}/decisions", response_model=Page[ProposalDecision])
def list_proposal_decisions(
    proposal_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    decision_service: ClinicalProposalDecisionService = Depends(
        get_clinical_proposal_decision_service
    ),
    paging: PaginationParams = Depends(pagination_params),
) -> Page[ProposalDecision]:
    items, total = decision_service.list_decisions(
        proposal_id, current_user=current_user, limit=paging.limit, offset=paging.offset
    )
    return Page[ProposalDecision](
        items=list(items), total=total, limit=paging.limit, offset=paging.offset
    )


@router.get("", response_model=Page[ClinicalProposal])
def list_proposals(
    patient_id: uuid.UUID,
    encounter_id: uuid.UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status", min_length=1, max_length=32),
    current_user: User = Depends(require_any_role),
    decision_service: ClinicalProposalDecisionService = Depends(
        get_clinical_proposal_decision_service
    ),
    paging: PaginationParams = Depends(pagination_params),
) -> Page[ClinicalProposal]:
    """One patient's proposals, optionally narrowed by encounter or status.

    Authorization is per patient and happens before the query; the repository
    filters in SQL so unauthorized rows are never read into the process.
    """

    items, total = decision_service.list_for_patient(
        patient_id,
        current_user=current_user,
        limit=paging.limit,
        offset=paging.offset,
        encounter_id=encounter_id,
        status=status_filter,
    )
    return Page[ClinicalProposal](
        items=items, total=total, limit=paging.limit, offset=paging.offset
    )
