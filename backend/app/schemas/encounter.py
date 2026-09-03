"""Encounter API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EncounterStatus


class EncounterCreate(BaseModel):
    """Payload for creating a new encounter (admin-only)."""

    patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)


class EncounterStatusUpdate(BaseModel):
    """Payload for transitioning an encounter's status."""

    status: EncounterStatus


class EncounterPublic(BaseModel):
    """Public representation of an encounter."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    assigned_doctor_id: uuid.UUID
    status: EncounterStatus
    reason: str
    created_at: datetime
    updated_at: datetime
