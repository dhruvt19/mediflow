"""Patient task API schema. Reads are scoped; there is no update contract."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import PatientTaskStatus


class PatientTaskPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID
    workflow_id: uuid.UUID
    action_execution_id: uuid.UUID
    title: str
    description: str
    status: PatientTaskStatus
    due_at: datetime | None
    created_at: datetime
    updated_at: datetime
