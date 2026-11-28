"""Persistence for workflow action executions."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import WorkflowActionStatus, WorkflowActionType
from app.models.workflow_action_execution import WorkflowActionExecution


class WorkflowActionExecutionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_natural_key(
        self,
        *,
        workflow_id: uuid.UUID,
        action_type: WorkflowActionType,
        idempotency_key: str,
    ) -> WorkflowActionExecution | None:
        statement = (
            select(WorkflowActionExecution)
            .where(
                WorkflowActionExecution.workflow_id == workflow_id,
                WorkflowActionExecution.action_type == action_type,
                WorkflowActionExecution.idempotency_key == idempotency_key,
            )
            .with_for_update()
        )
        return self._session.execute(statement).scalars().first()

    def create(
        self,
        *,
        workflow_id: uuid.UUID,
        encounter_id: uuid.UUID,
        patient_id: uuid.UUID,
        action_type: WorkflowActionType,
        idempotency_key: str,
        input_metadata: dict[str, Any],
        created_by_id: uuid.UUID,
    ) -> WorkflowActionExecution:
        execution = WorkflowActionExecution(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            patient_id=patient_id,
            action_type=action_type,
            status=WorkflowActionStatus.PENDING,
            idempotency_key=idempotency_key,
            input_metadata=input_metadata,
            result_metadata={},
            created_by_id=created_by_id,
        )
        self._session.add(execution)
        self._session.flush()
        return execution

    def list_for_workflow(
        self, workflow_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[WorkflowActionExecution], int]:
        base = select(WorkflowActionExecution).where(
            WorkflowActionExecution.workflow_id == workflow_id
        )
        total = self._session.execute(
            select(func.count()).select_from(base.subquery())
        ).scalar_one()
        statement = (
            base.order_by(
                WorkflowActionExecution.created_at.desc(), WorkflowActionExecution.id.desc()
            )
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(statement).scalars().all()), total
