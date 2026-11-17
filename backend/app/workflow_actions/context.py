"""Values passed from the application service into a handler."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.models.enums import CommunicationDraftType
from app.models.user import User


@dataclass(frozen=True)
class FollowUpAppointmentParameters:
    scheduled_start: datetime
    scheduled_end: datetime
    reason: str


@dataclass(frozen=True)
class PatientTaskParameters:
    title: str
    description: str
    due_at: datetime | None


@dataclass(frozen=True)
class CommunicationDraftParameters:
    communication_type: CommunicationDraftType
    subject: str
    body: str


ActionParameters = (
    FollowUpAppointmentParameters | PatientTaskParameters | CommunicationDraftParameters
)


@dataclass(frozen=True)
class WorkflowActionContext:
    """Authorized, server-derived scope plus the validated parameters.

    ``patient_id`` and ``assigned_doctor_id`` come from the encounter row.
    Handlers must not replace them with caller-supplied identifiers.
    """

    execution_id: uuid.UUID
    workflow_id: uuid.UUID
    encounter_id: uuid.UUID
    patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    actor: User
    parameters: ActionParameters
    correlation_id: str | None = None


@dataclass(frozen=True)
class WorkflowActionOutcome:
    resource_type: str
    resource_id: uuid.UUID
