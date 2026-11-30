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

import csv
import io
import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, AuditOutcome
from app.repositories.audit_event_repository import AuditEventRepository
from app.services.audit_metadata_policy import AuditMetadataPolicy

#: Hard ceiling on one export (AUD-007). The most recent matching events are
#: exported first, exactly as the list endpoint orders them.
AUDIT_EXPORT_ROW_CAP = 10_000
AUDIT_EXPORT_COLUMNS = (
    "id",
    "created_at",
    "actor_id",
    "action",
    "entity_type",
    "entity_id",
    "outcome",
    "event_metadata",
)
# A spreadsheet treats a cell starting with one of these as a formula.
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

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

    def __init__(self, session: Session, *, policy: AuditMetadataPolicy | None = None) -> None:
        self._session = session
        self._repository = AuditEventRepository(session)
        # Strict (raise) under test so CI catches content in audit metadata;
        # elsewhere redact and log, so an action never fails on its audit row.
        self._policy = policy or AuditMetadataPolicy(strict=get_settings().app_env == "test")

    def record(
        self,
        *,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        outcome: AuditOutcome = AuditOutcome.SUCCESS,
        metadata: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> None:
        # Explicit durable context takes precedence over caller metadata. Never
        # mutate the supplied dictionary or derive tracing from authorization.
        event_metadata = dict(metadata or {})
        if correlation_id is not None:
            event_metadata["correlation_id"] = correlation_id
        safe_metadata = self._policy.apply(self._sanitize(event_metadata))
        self._repository.create(
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            outcome=outcome,
            event_metadata=safe_metadata,
        )

    def record_many(
        self,
        *,
        actor_id: uuid.UUID | None,
        action: str,
        entity_type: str,
        entity_ids: Iterable[uuid.UUID],
        metadata: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> None:
        """One event per entity, inserted together (AUD-044); same policy as ``record``."""

        event_metadata = dict(metadata or {})
        if correlation_id is not None:
            event_metadata["correlation_id"] = correlation_id
        safe_metadata = self._policy.apply(self._sanitize(event_metadata))
        events = [
            AuditEvent(
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                outcome=AuditOutcome.SUCCESS,
                event_metadata=dict(safe_metadata),
            )
            for entity_id in entity_ids
        ]
        if events:
            self._repository.create_many(events)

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

    def export_events(
        self,
        *,
        exported_by: uuid.UUID,
        export_format: str,
        row_cap: int = AUDIT_EXPORT_ROW_CAP,
        correlation_id: str | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        actor_id: uuid.UUID | None = None,
        occurred_from: datetime | None = None,
        occurred_to: datetime | None = None,
    ) -> AuditExport:
        """Admin-only bulk read with the list endpoint's filters and ordering.

        Records exactly one ``audit_log.exported`` event (after the rows are
        read, so it is never part of its own export). Like :meth:`record`,
        this does not commit: the endpoint commits before it returns the file.
        Reading the audit log through the list endpoint is deliberately not
        audited, so there is no recursion.
        """

        filters = {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "actor_id": actor_id,
            "occurred_from": occurred_from,
            "occurred_to": occurred_to,
        }
        events, total = self._repository.list_paginated(
            limit=row_cap,
            offset=0,
            entity_type=entity_type,
            entity_id=entity_id,
            actor_id=actor_id,
            occurred_from=occurred_from,
            occurred_to=occurred_to,
        )
        export = AuditExport(
            export_id=uuid.uuid4(), events=events, total_matching=total, row_cap=row_cap
        )
        self.record(
            actor_id=exported_by,
            action=AuditAction.AUDIT_LOG_EXPORTED.value,
            entity_type="audit_log",
            entity_id=export.export_id,
            metadata={
                "format": export_format,
                "row_count": len(events),
                "truncated": export.truncated,
                # Which filters were applied, never their values.
                "filters": sorted(name for name, value in filters.items() if value is not None),
            },
            correlation_id=correlation_id,
        )
        return export

    @staticmethod
    def _sanitize(metadata: dict[str, Any]) -> dict[str, Any]:
        offending = _FORBIDDEN_METADATA_KEYS & {key.lower() for key in metadata}
        if offending:
            raise ValueError(
                f"Refusing to write sensitive keys to audit metadata: {sorted(offending)}"
            )
        return metadata


@dataclass(frozen=True)
class AuditExport:
    """The rows of one export and whether the row cap cut it short."""

    export_id: uuid.UUID
    events: list[AuditEvent]
    total_matching: int
    row_cap: int

    @property
    def truncated(self) -> bool:
        return self.total_matching > len(self.events)


def audit_events_csv(events: Iterable[AuditEvent]) -> str:
    """Render audit events as CSV (RFC 4180, header row first).

    ``event_metadata`` is one compact JSON cell with sorted keys. Any cell that
    a spreadsheet would evaluate as a formula is prefixed with ``'``.
    """

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(AUDIT_EXPORT_COLUMNS)
    for event in events:
        outcome = event.outcome.value if isinstance(event.outcome, AuditOutcome) else event.outcome
        writer.writerow(
            _csv_cell(value)
            for value in (
                str(event.id),
                event.created_at.isoformat() if event.created_at else "",
                str(event.actor_id) if event.actor_id else "",
                event.action,
                event.entity_type,
                str(event.entity_id),
                str(outcome),
                json.dumps(event.event_metadata or {}, sort_keys=True, separators=(",", ":")),
            )
        )
    return buffer.getvalue()


def _csv_cell(value: str) -> str:
    return f"'{value}" if value.startswith(_CSV_FORMULA_PREFIXES) else value
