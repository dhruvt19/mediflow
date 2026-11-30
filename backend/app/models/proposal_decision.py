"""Clinical proposal decision persistence model (Phase 11C-2).

A decision is an **immutable historical event**: the record of one clinician's
decision on one proposal, together with a snapshot of exactly what they were
shown. The proposal row's ``status`` is only a projection for fast reads - this
table is what lets MediFlow reconstruct, months later, what the model proposed,
what evidence backed it, which model produced it, who reviewed it, when, what
they decided, and why.

Rows are **append-only**: no update path exists in the repository and a
database trigger rejects UPDATE and DELETE outright, mirroring ``AuditEvent``
and ``PreVisitSummary``. The database enforces this; repository and service
discipline are deliberately not load-bearing.

Foreign keys use the repository's established ``NO ACTION`` policy, so a
proposal with decisions cannot be deleted out from under its own history.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DDL,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# DB-level append-only enforcement (Phase 11C-2). Duplicated - not shared -
# with the Alembic migration for exactly the reason documented on
# ``AuditEvent``: the test suite builds its schema with
# ``Base.metadata.create_all``, not by running migrations, so the invariant
# must be registered on the table for both paths to be protected.
_APPEND_ONLY_TRIGGER_SQL = DDL(
    """
    CREATE OR REPLACE FUNCTION prevent_proposal_decision_mutation()
    RETURNS trigger AS $$
    BEGIN
        RAISE EXCEPTION 'proposal_decisions is append-only: %% is not permitted', TG_OP;
    END;
    $$ LANGUAGE plpgsql;

    DROP TRIGGER IF EXISTS trg_proposal_decisions_immutable ON proposal_decisions;

    CREATE TRIGGER trg_proposal_decisions_immutable
    BEFORE UPDATE OR DELETE ON proposal_decisions
    FOR EACH ROW EXECUTE FUNCTION prevent_proposal_decision_mutation();
    """
)


class ProposalDecision(Base):
    """One immutable clinician decision against one proposal version."""

    __tablename__ = "proposal_decisions"

    # Same duplication rationale as ``ClinicalProposal.__table_args__`` and the
    # append-only trigger above: the invariant must exist whether the schema is
    # built by migration or by ``Base.metadata.create_all``.
    __table_args__ = (
        CheckConstraint("proposal_version >= 1", name="proposal_decision_version_positive"),
        CheckConstraint(
            "decision IN ('accepted','modified','rejected')", name="proposal_decision_value"
        ),
        CheckConstraint(
            "decision <> 'rejected' OR (decision_reason IS NOT NULL "
            "AND btrim(decision_reason) <> '')",
            name="proposal_decision_rejection_reason_required",
        ),
        CheckConstraint(
            "(decision = 'modified') = (modification IS NOT NULL)",
            name="proposal_decision_modification_matches_decision",
        ),
        CheckConstraint(
            "decision <> 'accepted' OR (decision_reason IS NULL OR btrim(decision_reason) = '')",
            name="proposal_decision_reason_only_for_rejection",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    proposal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("clinical_proposals.id"), nullable=False, index=True
    )
    #: The proposal version this decision was made against. A decision recorded
    #: against a stale version is rejected by the service, never applied here.
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)

    #: ``ProposalStatus`` terminal value: accepted / modified / rejected.
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    #: Required when rejecting; optional otherwise (CHECK-enforced).
    decision_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    #: Present only for a MODIFIED decision (CHECK-enforced).
    modification: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    #: The proposal exactly as displayed, as an immutable JSONB snapshot. This
    #: exists because ``current proposal != necessarily the proposal the
    #: clinician saw``: the proposal row can advance after this decision, and
    #: history must not change with it.
    proposal_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    decided_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"ProposalDecision(id={self.id!r}, decision={self.decision!r})"


event.listen(ProposalDecision.__table__, "after_create", _APPEND_ONLY_TRIGGER_SQL)
