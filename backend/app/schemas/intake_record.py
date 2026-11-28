"""Intake record API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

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
    """Payload for editing an existing intake record.

    ``version`` is the version the edit was made against (AUD-050).
    """

    version: int = Field(ge=1)


class IntakeRecordPublic(BaseModel):
    """Public representation of an intake record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    encounter_id: uuid.UUID
    structured_fields: dict[Any, Any]
    validation_status: IntakeValidationStatus
    recorded_by_id: uuid.UUID
    version: int
    created_at: datetime
    updated_at: datetime
