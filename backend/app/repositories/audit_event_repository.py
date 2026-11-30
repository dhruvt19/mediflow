"""Data-access operations for the ``AuditEvent`` entity.

Deliberately exposes only ``create`` and read/list operations — there is no
``update``/``delete`` method here on principle, in addition to the
DB-level trigger enforcing the same rule (see the audit_events migration).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.enums import AuditOutcome


class AuditEventRepository:
    """Repository for ``AuditEvent`` persistence operations (append-only)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        event_metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        """Insert an audit event using the caller's existing session.

        This method never calls ``commit()`` — it deliberately reuses
        whatever transaction the calling domain service already has open,
        so the audit write and the domain mutation succeed or fail
        together (see Phase 2 spec Section 15).
        """

        event = AuditEvent(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            outcome=outcome,
            event_metadata=event_metadata or {},
        )
        self._session.add(event)
        self._session.flush()
        return event

    def create_many(self, events: list[AuditEvent]) -> list[AuditEvent]:
        """Insert several events with a single flush (AUD-044).

        SQLAlchemy batches the INSERTs, so recording one event per row of a
        page costs one round trip instead of one per row.
        """

        self._session.add_all(events)
        self._session.flush()
        return events

    def get_by_id(self, event_id: uuid.UUID) -> AuditEvent | None:
        return self._session.get(AuditEvent, event_id)

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        actor_id: uuid.UUID | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
    ) -> tuple[list[AuditEvent], int]:
        statement = select(AuditEvent)
        count_statement = select(func.count()).select_from(AuditEvent)

        filters = []
        if entity_type is not None:
            filters.append(AuditEvent.entity_type == entity_type)
        if entity_id is not None:
            filters.append(AuditEvent.entity_id == entity_id)
        if actor_id is not None:
            filters.append(AuditEvent.actor_id == actor_id)
        if occurred_from is not None:
            filters.append(AuditEvent.created_at >= occurred_from)
        if occurred_to is not None:
            filters.append(AuditEvent.created_at <= occurred_to)

        for condition in filters:
            statement = statement.where(condition)
            count_statement = count_statement.where(condition)

        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)
        items = list(self._session.execute(statement).scalars().all())
        return items, total
