"""Audit trail recording.

CRITICAL (Phase 2 spec Section 15): ``record`` must reuse the *same*
SQLAlchemy ``Session``/transaction the calling domain service is already
using, and must never call ``commit()`` itself. This is what makes the
domain mutation and its audit event atomic — if the domain service's own
commit fails or is rolled back, the audit insert (still pending/flushed
but uncommitted on the same connection) rolls back with it. See
``tests/test_audit_rollback.py`` for the test that actually proves this.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent
from app.models.enums import AuditOutcome
from app.repositories.audit_event_repository import AuditEventRepository

# Keys that must never appear in audit metadata, defense-in-depth against a
# caller accidentally passing a whole model/schema dict through.
_FORBIDDEN_METADATA_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "jwt",
    "secret",
    "authorization",
}


class AuditService:
    """Records audit events within the caller's existing transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repository = AuditEventRepository(session)

    def record(
        self,
        *,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        metadata: dict | None = None,
        correlation_id: str | None = None,
    ) -> None:
        # Explicit durable context takes precedence over caller metadata. Never
        # mutate the supplied dictionary or derive tracing from authorization.
        event_metadata = dict(metadata or {})
        if correlation_id is not None:
            event_metadata["correlation_id"] = correlation_id
        safe_metadata = self._sanitize(event_metadata)
        self._repository.create(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            outcome=outcome,
            event_metadata=safe_metadata,
        )

    def list_events(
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
        """Admin-only read access to the audit trail (Phase 2 RBAC plan)."""

        return self._repository.list_paginated(
            limit=limit,
            offset=offset,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_id=actor_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
        )

    @staticmethod
    def _sanitize(metadata: dict) -> dict:
        offending = _FORBIDDEN_METADATA_KEYS & {key.lower() for key in metadata}
        if offending:
            raise ValueError(
                f"Refusing to write sensitive keys to audit metadata: {sorted(offending)}"
            )
        return metadata
