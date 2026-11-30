"""A clinician's decision on an AI documentation draft (AUD-050).

The review decision used to live only in the append-only audit trail, together
with the reviewer's free-text rejection reason. Audit rows can never be changed
or erased, so clinical free text does not belong there. The decision is a
normal, correctable domain row instead; the audit event references it by id
and records only that a reason was given.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowReviewDecision(Base):
    """One approve/reject decision on a workflow's current draft."""

    __tablename__ = "workflow_review_decisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    encounter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("encounters.id"), nullable=False, index=True
    )
    #: The draft revision the decision was made on, when one existed.
    revision_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_revisions.id"), nullable=True, index=True
    )
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    regenerate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    #: The reviewer's explanation (required for a rejection). Clinical free
    #: text: kept here, where it can be corrected, never in the audit trail.
    reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
