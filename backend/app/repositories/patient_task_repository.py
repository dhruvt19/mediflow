"""Persistence for patient tasks created by the action engine."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.encounter import Encounter
from app.models.enums import PatientTaskStatus
from app.models.patient_task import PatientTask


class PatientTaskRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, task_id: uuid.UUID) -> PatientTask | None:
        return self._session.get(PatientTask, task_id)

    def get_by_action_execution_id(self, action_execution_id: uuid.UUID) -> PatientTask | None:
        statement = select(PatientTask).where(
            PatientTask.action_execution_id == action_execution_id
        )
        return self._session.execute(statement).scalars().first()

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID,
        workflow_id: uuid.UUID,
        action_execution_id: uuid.UUID,
        title: str,
        description: str,
        due_at: datetime | None,
        created_by_id: uuid.UUID,
    ) -> PatientTask:
        task = PatientTask(
            patient_id=patient_id,
            encounter_id=encounter_id,
            workflow_id=workflow_id,
            action_execution_id=action_execution_id,
            title=title,
            description=description,
            due_at=due_at,
            status=PatientTaskStatus.OPEN,
            created_by_id=created_by_id,
        )
        self._session.add(task)
        self._session.flush()
        return task

    def list_visible(
        self,
        *,
        limit: int,
        offset: int,
        assigned_doctor_id: uuid.UUID | None,
    ) -> tuple[list[PatientTask], int]:
        statement = select(PatientTask).join(Encounter, Encounter.id == PatientTask.encounter_id)
        count_statement = (
            select(func.count())
            .select_from(PatientTask)
            .join(Encounter, Encounter.id == PatientTask.encounter_id)
        )
        if assigned_doctor_id is not None:
            statement = statement.where(Encounter.assigned_doctor_id == assigned_doctor_id)
            count_statement = count_statement.where(
                Encounter.assigned_doctor_id == assigned_doctor_id
            )
        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(PatientTask.created_at.desc(), PatientTask.id.desc())
        statement = statement.limit(limit).offset(offset)
        return list(self._session.execute(statement).scalars().all()), total
