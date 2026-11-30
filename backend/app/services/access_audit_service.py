"""Recording reads of patient health information (AUD-007).

Used only by GET handlers, never by domain services: the same service read
methods also authorize writes (``run_idempotent(authorize=...)``) and serve
workflow nodes, and neither of those is a person viewing a record.

Unlike :class:`~app.services.audit_service.AuditService`, :meth:`record_read`
commits. A read has no domain mutation to be atomic with, and the request's
session is otherwise closed (rolled back) without a commit, so an uncommitted
read event would silently vanish. The commit runs before the response is
built; if it fails the request fails, so no patient data is returned without
its audit row. See ``app.core.access_audit`` for the full policy.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping

from sqlalchemy.orm import Session

from app.core.access_audit import claim_read, current_correlation_id, safe_access_metadata
from app.models.enums import AuditAction
from app.models.user import User
from app.services.audit_service import AuditService


class AccessAuditService:
    """Writes one read event per (action, entity) per request, and commits it."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._audit = AuditService(session)

    def record_read(
        self,
        *,
        actor: User,
        action: AuditAction,
        entity_type: str,
        entity_id: uuid.UUID,
        metadata: Mapping[str, object] | None = None,
    ) -> None:
        safe_metadata = safe_access_metadata(metadata)
        if not claim_read(action.value, entity_type, entity_id):
            return
        self._audit.record(
            actor_id=actor.id,
            action=action.value,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata=safe_metadata,
            correlation_id=current_correlation_id(),
        )
        self._session.commit()

    def record_reads(
        self,
        *,
        actor: User,
        action: AuditAction,
        entity_type: str,
        entity_ids: Iterable[uuid.UUID],
    ) -> None:
        """A read event for each entity shown, in one insert and one commit (AUD-044).

        Used where a page displays several patients at once (e.g. names in a
        list): every patient seen is still audited, as a per-row fetch did, but
        without one round trip and one commit per row.
        """

        fresh = [
            entity_id
            for entity_id in dict.fromkeys(entity_ids)
            if claim_read(action.value, entity_type, entity_id)
        ]
        if not fresh:
            return
        self._audit.record_many(
            actor_id=actor.id,
            action=action.value,
            entity_type=entity_type,
            entity_ids=fresh,
            correlation_id=current_correlation_id(),
        )
        self._session.commit()

    def record_list(
        self,
        *,
        actor: User,
        action: AuditAction,
        entity_type: str,
        entity_id: uuid.UUID,
        result_count: int,
    ) -> None:
        """One event for a list scoped to a single patient/encounter, never per row."""

        self.record_read(
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            metadata={"result_count": result_count},
        )
