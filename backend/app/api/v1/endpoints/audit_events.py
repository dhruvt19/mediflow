"""Audit event endpoints — read-only, admin-only (Phase 2 RBAC plan).

There is deliberately no create/update/delete endpoint here: audit events
are written only internally by domain services via ``AuditService``, and
are protected from mutation at the database level (see the audit_events
migration).

Reading the list is not itself audited (that would audit the audit log
recursively). An export (AUD-007) writes exactly one ``audit_log.exported``
event, committed before the file is returned.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.access_audit import current_correlation_id
from app.dependencies.db import get_db
from app.dependencies.rbac import require_admin
from app.dependencies.services import get_audit_service
from app.models.user import User
from app.schemas.audit_event import AuditEventPublic
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.services.audit_service import AUDIT_EXPORT_ROW_CAP, AuditService, audit_events_csv

router = APIRouter(prefix="/audit-events", tags=["audit-events"])

_EXPORT_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


@router.get("", response_model=Page[AuditEventPublic])
def list_audit_events(  # require_admin guard, unread  # pylint: disable=unused-argument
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


@router.get("/export")
def export_audit_events(
    export_format: Literal["csv", "json"] = Query(default="csv", alias="format"),
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    occurred_from: datetime | None = None,
    occurred_to: datetime | None = None,
    current_user: User = Depends(require_admin),
    audit_service: AuditService = Depends(get_audit_service),
    db: Session = Depends(get_db),
) -> Response:
    """Download the matching audit events as CSV (default) or JSON.

    Same filters and newest-first ordering as the list endpoint, capped at
    ``AUDIT_EXPORT_ROW_CAP`` rows; ``X-Audit-Export-Truncated`` (and the JSON
    envelope's ``truncated``) say whether the cap cut the result short. The
    export event is committed before the file is returned: if it cannot be
    recorded, nothing is exported.
    """

    export = audit_service.export_events(
        exported_by=current_user.id,
        export_format=export_format,
        row_cap=AUDIT_EXPORT_ROW_CAP,
        correlation_id=current_correlation_id(),
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        occurred_from=occurred_from,
        occurred_to=occurred_to,
    )
    db.commit()

    exported_at = datetime.now(UTC)
    filename = f"mediflow-audit-log-{exported_at:%Y%m%dT%H%M%SZ}.{export_format}"
    headers = {
        **_EXPORT_HEADERS,
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Audit-Export-Truncated": "true" if export.truncated else "false",
    }
    if export_format == "json":
        return JSONResponse(
            content={
                "exported_at": exported_at.isoformat(),
                "row_cap": export.row_cap,
                "total_matching": export.total_matching,
                "truncated": export.truncated,
                "items": [
                    AuditEventPublic.model_validate(event).model_dump(mode="json")
                    for event in export.events
                ],
            },
            headers=headers,
        )
    return Response(content=audit_events_csv(export.events), media_type="text/csv", headers=headers)
