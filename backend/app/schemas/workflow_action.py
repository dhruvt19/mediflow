"""API contracts for the workflow action engine.

The request is a closed discriminated union. Fields that identify the
patient, encounter, doctor, or workflow are not accepted here; the server
derives them from the approved workflow.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import WorkflowActionStatus, WorkflowActionType
from app.models.workflow_action_execution import WorkflowActionExecution


def _require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise ValueError("must be timezone-aware")
    return value


def _strip_text(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("must not be blank")
    return stripped


class CreateFollowUpAppointmentRequest(BaseModel):
    action_type: Literal[WorkflowActionType.CREATE_FOLLOW_UP_APPOINTMENT]
    scheduled_start: datetime
    scheduled_end: datetime
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def _aware(cls, value: datetime) -> datetime:
        return _require_aware(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_text(value)
        return value


class CreatePatientTaskRequest(BaseModel):
    action_type: Literal[WorkflowActionType.CREATE_PATIENT_TASK]
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    due_at: datetime | None = None

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_text(value)
        return value

    @field_validator("description", mode="before")
    @classmethod
    def _description(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("due_at")
    @classmethod
    def _due(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _require_aware(value)


class GenerateCommunicationDraftRequest(BaseModel):
    action_type: Literal[WorkflowActionType.GENERATE_PATIENT_COMMUNICATION_DRAFT]
    communication_type: Literal[
        "patient_message",
        "follow_up_summary",
        "care_instruction",
    ]
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=8000)

    @field_validator("subject", "body", mode="before")
    @classmethod
    def _text(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_text(value)
        return value


WorkflowActionExecuteRequest = Annotated[
    CreateFollowUpAppointmentRequest | CreatePatientTaskRequest | GenerateCommunicationDraftRequest,
    Field(discriminator="action_type"),
]


class AlternativeSlot(BaseModel):
    """A free slot suggested after a conflicting follow-up (AUD-029)."""

    scheduled_start: datetime
    scheduled_end: datetime


class WorkflowActionExecutionPublic(BaseModel):
    """Action outcome. Clinical free text stays on the resource, not here."""

    id: uuid.UUID
    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    action_type: WorkflowActionType
    status: WorkflowActionStatus
    resource_type: str | None = None
    resource_id: uuid.UUID | None = None
    error_code: str | None = None
    error_message: str | None = None
    alternative_slots: list[AlternativeSlot] = Field(default_factory=list)
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


def execution_public(execution: WorkflowActionExecution) -> WorkflowActionExecutionPublic:
    resource_type = execution.result_metadata.get("resource_type")
    raw_resource_id = execution.result_metadata.get("resource_id")
    resource_id = uuid.UUID(str(raw_resource_id)) if raw_resource_id else None
    return WorkflowActionExecutionPublic(
        id=execution.id,
        workflow_id=execution.workflow_id,
        encounter_id=execution.encounter_id,
        patient_id=execution.patient_id,
        action_type=execution.action_type,
        status=execution.status,
        resource_type=str(resource_type) if resource_type else None,
        resource_id=resource_id,
        error_code=execution.error_code,
        error_message=execution.error_message,
        alternative_slots=[
            AlternativeSlot.model_validate(item)
            for item in execution.result_metadata.get("alternative_slots") or []
        ],
        created_at=execution.created_at,
        started_at=execution.started_at,
        completed_at=execution.completed_at,
    )
