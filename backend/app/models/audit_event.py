"""Audit event persistence model.

``audit_events`` is append-only by design:
  * No API endpoint exists (or ever should exist) to update/delete a row.
  * A PostgreSQL trigger (created in this table's migration) additionally
    rejects any UPDATE/DELETE against this table at the database level,
    regardless of which role issues it — this is a *tamper-resistant*
    guarantee for the application's own connection, not a claim of general
    immutability (a superuser could still disable the trigger; full
    DB-role separation is deferred, see migration docstring/README).

There is deliberately no ``updated_at`` column — an audit row is written
once and never touched again.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DDL, DateTime, Enum, ForeignKey, String, Uuid, event, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AuditOutcome

# DB-level append-only enforcement (confirmed Phase 2 decision, Section 14):
# a trigger rejects any UPDATE/DELETE against this table regardless of
# which role issues it, even the application's own connection/table owner
# — a plain REVOKE would NOT stop the table owner, which is why a trigger
# (not a GRANT/REVOKE) is used here. This is duplicated (not shared) with
# the audit_events Alembic migration for the same reason as the
# btree_gist DDL in ``app.models.appointment``: the test suite creates its
# schema via ``Base.metadata.create_all``, not by running migrations.
#
# Scope of the guarantee: this stops the application (and any ordinary SQL
# client using the same role) from mutating audit history. It does NOT
# stop a Postgres superuser from running `ALTER TABLE ... DISABLE
# TRIGGER ...` first — full protection against that would require
# DB-role separation, which is out of scope for Phase 2 (see README).
_AUDIT_IMMUTABLE_TRIGGER_SQL = DDL(
    """
    CREATE OR REPLACE FUNCTION prevent_audit_event_mutation()
    RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'audit_events is append-only: %% is not permitted', TG_OP;
    END;
    $$ LANGUAGE plpgsql;

    DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;

    CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();
    """
)

_outcome_type = Enum(
    AuditOutcome,
    name="audit_outcome",
    native_enum=False,
    length=20,
    create_constraint=True,
    values_callable=lambda enum_cls: [member.value for member in enum_cls],
)


class AuditEvent(Base):
    """An immutable record of who did what, to which object, and when."""

    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    outcome: Mapped[AuditOutcome] = mapped_column(
        _outcome_type, nullable=False, default=AuditOutcome.SUCCESS
    )
    event_metadata: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"AuditEvent(action={self.action!r}, entity_type={self.entity_type!r})"


event.listen(AuditEvent.__table__, "after_create", _AUDIT_IMMUTABLE_TRIGGER_SQL)
