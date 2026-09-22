"""Communication draft API schema. Status is always draft; nothing is sent."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import CommunicationDraftStatus, CommunicationDraftType


class CommunicationDraftPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID
    workflow_id: uuid.UUID
    action_execution_id: uuid.UUID
    communication_type: CommunicationDraftType
    subject: str
    body: str
    status: CommunicationDraftStatus
    created_at: datetime
    updated_at: datetime
