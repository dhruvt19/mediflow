"""Persistence for clinician review decisions on AI drafts (AUD-050)."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.workflow_review_decision import WorkflowReviewDecision


class WorkflowReviewDecisionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        revision_id: uuid.UUID | None,
        decision: str,
        regenerate: bool,
        reason: str | None,
        reviewer_id: uuid.UUID,
    ) -> WorkflowReviewDecision:
        row = WorkflowReviewDecision(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            revision_id=revision_id,
            decision=decision,
            regenerate=regenerate,
            reason=reason,
            reviewer_id=reviewer_id,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def list_for_workflow(self, workflow_id: uuid.UUID) -> list[WorkflowReviewDecision]:
        statement = (
            select(WorkflowReviewDecision)
            .where(WorkflowReviewDecision.workflow_id == workflow_id)
            .order_by(WorkflowReviewDecision.created_at, WorkflowReviewDecision.id)
        )
        return list(self._session.scalars(statement))
