"""Create and read patient tasks. Creation is only for the action handler."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.exceptions import (
    EncounterNotFoundError,
    PatientTaskNotFoundError,
    WorkflowActionValidationError,
)
from app.models.enums import AuditAction, UserRole
from app.models.patient_task import PatientTask
from app.models.user import User
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.patient_task_repository import PatientTaskRepository
from app.services.audit_service import AuditService
from app.services.encounter_service import EncounterService


class PatientTaskService:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._tasks = PatientTaskRepository(session)
        self._encounters = EncounterRepository(session)
        self._encounter_service = EncounterService(session)
        self._audit = AuditService(session)

    def create_from_action(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID,
        workflow_id: uuid.UUID,
        action_execution_id: uuid.UUID,
        title: str,
        description: str,
        due_at: datetime | None,
        actor: User,
        correlation_id: str | None = None,
    ) -> PatientTask:
        encounter = self._encounters.get_by_id(encounter_id)
        if encounter is None or encounter.patient_id != patient_id:
            raise WorkflowActionValidationError("The patient does not match the encounter.")
        if encounter.assigned_doctor_id != actor.id:
            raise WorkflowActionValidationError("The actor is not the encounter's assigned doctor.")

        task = self._tasks.create(
            patient_id=patient_id,
            encounter_id=encounter_id,
            workflow_id=workflow_id,
            action_execution_id=action_execution_id,
            title=title,
            description=description,
            due_at=due_at,
            created_by_id=actor.id,
        )
        self._audit.record(
            actor_id=actor.id,
            action=AuditAction.PATIENT_TASK_CREATED.value,
            correlation_id=correlation_id,
            entity_type="patient_task",
            entity_id=task.id,
            metadata={
                "workflow_id": str(workflow_id),
                "encounter_id": str(encounter_id),
                "action_execution_id": str(action_execution_id),
            },
        )
        return task

    def get_task(self, task_id: uuid.UUID, *, current_user: User) -> PatientTask:
        task = self._tasks.get_by_id(task_id)
        if task is None:
            raise PatientTaskNotFoundError()
        self._require_visible(task.encounter_id, current_user=current_user)
        return task

    def list_tasks(
        self, *, limit: int, offset: int, current_user: User
    ) -> tuple[list[PatientTask], int]:
        doctor_id = current_user.id if current_user.role is UserRole.DOCTOR else None
        return self._tasks.list_visible(limit=limit, offset=offset, assigned_doctor_id=doctor_id)

    def _require_visible(self, encounter_id: uuid.UUID, *, current_user: User) -> None:
        try:
            self._encounter_service.get_scoped_encounter(encounter_id, current_user=current_user)
        except EncounterNotFoundError:
            raise PatientTaskNotFoundError() from None
