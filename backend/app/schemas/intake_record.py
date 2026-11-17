"""Intake record API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import IntakeValidationStatus
from app.schemas.resource_budgets import BoundedIntakeFields


class IntakeRecordCreate(BaseModel):
    """Payload for manually recording intake data for an encounter."""

    structured_fields: BoundedIntakeFields = Field(
        min_length=1,
        description=(
            "Manually-entered structured intake data, e.g. "
            '{"chief_complaint": "...", "allergies": "...", "current_medications": "..."}.'
        ),
    )


class IntakeRecordUpdate(IntakeRecordCreate):
    """Payload for editing an existing intake record."""


class IntakeRecordPublic(BaseModel):
    """Public representation of an intake record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    encounter_id: uuid.UUID
    structured_fields: dict
    validation_status: IntakeValidationStatus
    recorded_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
