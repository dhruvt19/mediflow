"""Read API for unsent communication drafts. There is no send endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.dependencies.rbac import require_any_role
from app.dependencies.services import get_communication_draft_service
from app.models.user import User
from app.schemas.communication_draft import CommunicationDraftPublic
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.communication_draft_service import CommunicationDraftService

router = APIRouter(prefix="/communication-drafts", tags=["communication-drafts"])


@router.get("", response_model=Page[CommunicationDraftPublic])
def list_communication_drafts(
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_any_role),
    draft_service: CommunicationDraftService = Depends(get_communication_draft_service),
) -> Page[CommunicationDraftPublic]:
    items, total = draft_service.list_drafts(
        limit=pagination.limit, offset=pagination.offset, current_user=current_user
    )
    return Page(
        items=[CommunicationDraftPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/{draft_id}", response_model=CommunicationDraftPublic)
def get_communication_draft(
    draft_id: uuid.UUID,
    current_user: User = Depends(require_any_role),
    draft_service: CommunicationDraftService = Depends(get_communication_draft_service),
) -> CommunicationDraftPublic:
    draft = draft_service.get_draft(draft_id, current_user=current_user)
    return CommunicationDraftPublic.model_validate(draft)
