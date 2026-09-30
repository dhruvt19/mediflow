"""Audit event endpoints — read-only, admin-only (Phase 2 RBAC plan).

There is deliberately no create/update/delete endpoint here: audit events
are written only internally by domain services via ``AuditService``, and
are protected from mutation at the database level (see the audit_events
migration).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends

from app.dependencies.rbac import require_admin
from app.dependencies.services import get_audit_service
from app.models.user import User
from app.schemas.audit_event import AuditEventPublic
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-events", tags=["audit-events"])


@router.get("", response_model=Page[AuditEventPublic])
def list_audit_events(  # unused current_user is the require_admin RBAC guard  # pylint: disable=unused-argument
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_admin),
    audit_service: AuditService = Depends(get_audit_service),
) -> Page[AuditEventPublic]:
    items, total = audit_service.list_events(
        limit=pagination.limit,
        offset=pagination.offset,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
    )
    return Page(
        items=[AuditEventPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )
