"""Idempotency key persistence model.

The UNIQUE constraint on ``(idempotency_key, endpoint, caller_id)`` is what
actually guarantees idempotency: two concurrent requests carrying the same key
for the same endpoint from the same caller cannot both successfully INSERT a
placeholder row, so at most one of them can proceed to perform the underlying
domain mutation. See ``app.services.idempotency_service.IdempotencyService``
for how this constraint is turned into a clean response for the loser of the
race.

AUD-040: keys are scoped to the caller, so one user's key can never replay
(and so disclose) another user's stored response, and rows are purged after
the retention window (``idempotency_retention_hours``), because a stored
response body can contain patient data. ``caller_id`` is NULL only on rows
written before scoping existed; ``NULLS NOT DISTINCT`` keeps those unique.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IdempotencyKey(Base):
    """A record of one idempotent request attempt and its stored response."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            "endpoint",
            "caller_id",
            name="uq_idempotency_keys_key_endpoint_caller",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    #: The authenticated user who reserved the key (AUD-040).
    caller_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"IdempotencyKey(key={self.idempotency_key!r}, endpoint={self.endpoint!r})"
