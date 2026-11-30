"""Clinical proposal persistence model (Phase 11C-2).

A proposal is the **current projection** of one workflow/review suggestion:
its ``status`` and ``version`` change as the clinician decides. The proposal
row is therefore mutable - but only ever through a version-guarded update, and
never in a way that destroys the immutable ``ProposalDecision`` history that
records what was actually shown and decided.

Design note on enum typing: like ``PreVisitSummary.generation_status``, the
lifecycle values are stored as ``String`` with a CHECK constraint rather than
a SQLAlchemy ``Enum``. The domain enums live in ``app.schemas.clinical_proposal``
(the 11C-1 contract) and converting at the service boundary keeps the model
layer from importing the schema layer. The values are still database-enforced.

Foreign keys use the repository's established policy - no ``ON DELETE``, i.e.
PostgreSQL ``NO ACTION`` - so a patient or encounter that has proposals cannot
be deleted out from under them.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ClinicalProposal(Base):
    """One AI-generated workflow/review proposal awaiting a human decision."""

    __tablename__ = "clinical_proposals"

    # Duplicated - not shared - with the Alembic migration, for the same reason
    # the append-only trigger is: the test suite builds its schema with
    # ``Base.metadata.create_all``, so invariants declared only in a migration
    # would not exist in tests and would appear to be unenforced.
    __table_args__ = (
        CheckConstraint("version >= 1", name="clinical_proposal_version_positive"),
        CheckConstraint(
            "status IN ('proposed','accepted','modified','rejected')",
            name="clinical_proposal_status",
        ),
        CheckConstraint(
            "kind IN ('review_medication_list','confirm_missing_information',"
            "'reconcile_conflicting_records','confirm_during_visit','other_workflow_review')",
            name="clinical_proposal_kind",
        ),
        CheckConstraint(
            "grounding_verdict IN ('supported','contradicted','unverifiable','unsupported')",
            name="clinical_proposal_grounding_verdict",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )

    #: ``ProposalKind`` value. No value exists for diagnosis/prescribing/
    #: dosage/treatment, so such a proposal cannot be stored at all.
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(1000), nullable=False)
    rationale: Mapped[str] = mapped_column(String(2000), nullable=False, default="")

    #: ``FactVerdict`` value: whether the record supports this proposal.
    grounding_verdict: Mapped[str] = mapped_column(String(32), nullable=False)
    #: ``VerdictReason`` code from the shared grounding cascade.
    grounding_reason: Mapped[str] = mapped_column(String(32), nullable=False)

    #: ``tuple[ClaimSource, ...]`` - clinical identifiers, never raw refs only.
    evidence: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    #: Internal ``FactEvidence`` reference strings. Traceability only.
    evidence_refs: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    #: ``tuple[SummaryConflict, ...]`` preserved verbatim from 11B analysis.
    conflicts: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    #: ``tuple[InformationGap, ...]`` preserved verbatim from 11B analysis.
    information_gaps: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    #: ``ProposalProvenance`` - model/prompt/schema/grounding versions.
    proposer: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    #: ``ProposalStatus`` value. A read projection; the authoritative history
    #: is the append-only ``ProposalDecision`` rows.
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    #: Optimistic-concurrency token, mirroring ``ClinicalDocument.version``.
    #: A decision is applied only when the proposal still carries the version
    #: the clinician reviewed.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_by_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"ClinicalProposal(id={self.id!r}, status={self.status!r})"
