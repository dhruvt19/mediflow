"""Pre-visit summary persistence model (Phase 11B).

A generated summary is a clinical artifact shown to a clinician. Because the
narrative is produced by a non-deterministic model, it must be kept exactly as
generated - regenerating would show the clinician something different from what
was shown at the time.

Rows are therefore **append-only**: no update path exists in the repository and
a database trigger rejects UPDATE and DELETE outright, mirroring
``audit_events``. Generating again creates a new row.

``version`` records generation order. It is explicitly **not** an optimistic
concurrency lock: there is nothing to lock on an immutable row. Concurrent
generation simply produces two independent rows.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DDL,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# DB-level append-only enforcement (Phase 11B). Duplicated - not shared - with
# the Alembic migration, for exactly the reason documented on ``AuditEvent``:
# the test suite builds its schema with ``Base.metadata.create_all``, not by
# running migrations, so the invariant has to be registered on the table for
# both paths to be protected. The database enforces this; repository and
# service discipline are deliberately not load-bearing.
_APPEND_ONLY_TRIGGER_SQL = DDL(
    """
    CREATE OR REPLACE FUNCTION prevent_pre_visit_summary_mutation()
    RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'pre_visit_summaries is append-only: %% is not permitted', TG_OP;
    END;
    $$ LANGUAGE plpgsql;

    DROP TRIGGER IF EXISTS trg_pre_visit_summaries_immutable ON pre_visit_summaries;

    CREATE TRIGGER trg_pre_visit_summaries_immutable
    BEFORE UPDATE OR DELETE ON pre_visit_summaries
    FOR EACH ROW EXECUTE FUNCTION prevent_pre_visit_summary_mutation();
    """
)


class PreVisitSummary(Base):
    """One immutable, generated pre-visit summary."""

    __tablename__ = "pre_visit_summaries"
    __table_args__ = (
        # Backstop for the per-patient advisory lock in next_version (AUD-050).
        UniqueConstraint("patient_id", "version", name="uq_pre_visit_summaries_patient_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )
    #: Generation order metadata. Not a concurrency lock - rows are immutable.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    generation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    #: The immutable summary content: claims, sections, conflicts, gaps, facts
    #: and history bounds. A clinical record, not a log; only ever returned
    #: through the explicit response schema.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    #: AUD-051: full provenance of the narrative (null for a degraded summary).
    llm_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prompt_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assertion_lexicon_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"PreVisitSummary(id={self.id!r}, patient_id={self.patient_id!r})"


event.listen(PreVisitSummary.__table__, "after_create", _APPEND_ONLY_TRIGGER_SQL)
