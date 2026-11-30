"""Audit event API schemas (read-only — there is deliberately no
create/update schema exposed through the API; audit events are only ever
written internally by ``AuditService``)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import AuditOutcome


class AuditEventPublic(BaseModel):
    """Public representation of an audit event."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    outcome: AuditOutcome
    event_metadata: dict[Any, Any]
    created_at: datetime
