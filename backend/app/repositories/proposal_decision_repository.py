"""Data-access operations for the ``ProposalDecision`` entity.

Deliberately has **no update and no delete**: a clinician's decision is
historical fact. A database trigger rejects UPDATE and DELETE outright, so the
absence of methods here is a convenience, not the guarantee.

The immutable ``proposal_snapshot`` is what makes history reconstructable:
reading a decision must never depend on the mutable proposal row.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.proposal_decision import ProposalDecision


class ProposalDecisionRepository:
    """Repository for ``ProposalDecision`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(
        self,
        *,
        proposal_id: uuid.UUID,
        proposal_version: int,
        decision: str,
        decision_reason: str | None,
        modification: str | None,
        proposal_snapshot: dict[str, Any],
        decided_by: uuid.UUID,
        decided_at: object,
        correlation_id: str | None,
    ) -> ProposalDecision:
        record = ProposalDecision(
            proposal_id=proposal_id,
            proposal_version=proposal_version,
            decision=decision,
            decision_reason=decision_reason,
            modification=modification,
            proposal_snapshot=proposal_snapshot,
            decided_by=decided_by,
            decided_at=decided_at,
            correlation_id=correlation_id,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def list_for_proposal(
        self, *, proposal_id: uuid.UUID, limit: int, offset: int
    ) -> tuple[list[ProposalDecision], int]:
        """The decision history for one proposal, oldest first."""

        where = ProposalDecision.proposal_id == proposal_id
        total = self._session.execute(
            select(func.count()).select_from(ProposalDecision).where(where)
        ).scalar_one()
        items = list(
            self._session.execute(
                select(ProposalDecision)
                .where(where)
                .order_by(ProposalDecision.decided_at.asc(), ProposalDecision.id.asc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, total

    def get_for_version(
        self, *, proposal_id: uuid.UUID, proposal_version: int
    ) -> ProposalDecision | None:
        """The decision recorded against one specific proposal version.

        This - not the mutable proposal row - is how "what did the clinician
        see at version N?" is answered. The snapshot is immutable, so the
        answer cannot change after the fact.
        """

        statement = (
            select(ProposalDecision)
            .where(
                ProposalDecision.proposal_id == proposal_id,
                ProposalDecision.proposal_version == proposal_version,
            )
            .order_by(ProposalDecision.decided_at.asc())
            .limit(1)
        )
        return self._session.execute(statement).scalars().first()

    def latest_for_proposal(self, *, proposal_id: uuid.UUID) -> ProposalDecision | None:
        statement = (
            select(ProposalDecision)
            .where(ProposalDecision.proposal_id == proposal_id)
            .order_by(ProposalDecision.decided_at.desc(), ProposalDecision.id.desc())
            .limit(1)
        )
        return self._session.execute(statement).scalars().first()
