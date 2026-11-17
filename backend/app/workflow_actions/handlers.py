"""One handler per action type. Each handler performs only its side effect."""

from __future__ import annotations

from app.core.exceptions import WorkflowActionValidationError
from app.models.enums import WorkflowActionType
from app.repositories.appointment_repository import AppointmentRepository
from app.schemas.appointment import AppointmentCreate
from app.services.appointment_service import AppointmentService
from app.services.communication_draft_service import CommunicationDraftService
from app.services.patient_task_service import PatientTaskService
from app.workflow_actions.context import (
    CommunicationDraftParameters,
    FollowUpAppointmentParameters,
    PatientTaskParameters,
    WorkflowActionContext,
    WorkflowActionOutcome,
)


class CreateFollowUpAppointmentHandler:
    def __init__(
        self, appointments: AppointmentService, appointment_rows: AppointmentRepository
    ) -> None:
        self._appointments = appointments
        self._appointment_rows = appointment_rows

    @property
    def action_type(self) -> WorkflowActionType:
        return WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT

    def execute(self, context: WorkflowActionContext) -> WorkflowActionOutcome:
        params = context.parameters
        if not isinstance(params, FollowUpAppointmentParameters):
            raise WorkflowActionValidationError("Parameters do not match the action type.")
        appointment = self._appointments.create_appointment(
            AppointmentCreate(
                patient_id=context.patient_id,
                doctor_id=context.assigned_doctor_id,
                encounter_id=context.encounter_id,
                scheduled_start=params.scheduled_start,
                scheduled_end=params.scheduled_end,
                reason=params.reason,
            ),
            current_user=context.actor,
            correlation_id=context.correlation_id,
        )
        try:
            self._appointment_rows.link_action_execution(appointment, context.execution_id)
        except ValueError as exc:
            raise WorkflowActionValidationError(
                "An existing appointment cannot be modified."
            ) from exc
        return WorkflowActionOutcome(resource_type="appointment", resource_id=appointment.id)


class CreatePatientTaskHandler:
    def __init__(self, tasks: PatientTaskService) -> None:
        self._tasks = tasks

    @property
    def action_type(self) -> WorkflowActionType:
        return WorkflowActionType.CREATE_PATIENT_TASK

    def execute(self, context: WorkflowActionContext) -> WorkflowActionOutcome:
        params = context.parameters
        if not isinstance(params, PatientTaskParameters):
            raise WorkflowActionValidationError("Parameters do not match the action type.")
        task = self._tasks.create_from_action(
            patient_id=context.patient_id,
            encounter_id=context.encounter_id,
            workflow_id=context.workflow_id,
            action_execution_id=context.execution_id,
            title=params.title,
            description=params.description,
            due_at=params.due_at,
            actor=context.actor,
            correlation_id=context.correlation_id,
        )
        return WorkflowActionOutcome(resource_type="patient_task", resource_id=task.id)


class GeneratePatientCommunicationDraftHandler:
    def __init__(self, drafts: CommunicationDraftService) -> None:
        self._drafts = drafts

    @property
    def action_type(self) -> WorkflowActionType:
        return WorkflowActionType.GENERATE_PATIENT_COMMUNICATION_DRAFT

    def execute(self, context: WorkflowActionContext) -> WorkflowActionOutcome:
        params = context.parameters
        if not isinstance(params, CommunicationDraftParameters):
            raise WorkflowActionValidationError("Parameters do not match the action type.")
        draft = self._drafts.create_from_action(
            patient_id=context.patient_id,
            encounter_id=context.encounter_id,
            workflow_id=context.workflow_id,
            action_execution_id=context.execution_id,
            communication_type=params.communication_type,
            subject=params.subject,
            body=params.body,
            actor=context.actor,
            correlation_id=context.correlation_id,
        )
        return WorkflowActionOutcome(resource_type="communication_draft", resource_id=draft.id)
