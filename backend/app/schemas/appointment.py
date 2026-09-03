"""Appointment API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import AppointmentStatus


class AppointmentCreate(BaseModel):
    """Payload for scheduling a new appointment (admin-only)."""

    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    encounter_id: uuid.UUID | None = None
    scheduled_start: datetime
    scheduled_end: datetime
    reason: str = Field(min_length=1, max_length=1000)


class AppointmentStatusUpdate(BaseModel):
    """Payload for cancelling/completing an appointment."""

    status: AppointmentStatus


class AppointmentPublic(BaseModel):
    """Public representation of an appointment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    encounter_id: uuid.UUID | None
    scheduled_start: datetime
    scheduled_end: datetime
    status: AppointmentStatus
    reason: str
    created_at: datetime
    updated_at: datetime
