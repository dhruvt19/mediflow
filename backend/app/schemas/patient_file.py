"""Patient file attachment API schemas.

Only *metadata* is ever returned to a client. The internal storage name is
deliberately absent from :class:`PatientFilePublic`: it is an implementation
detail of ``FileStorage``, and leaking it would let a caller probe the storage
layout. Downloads always go through ``GET /patient-files/{id}/content``, which
resolves the object server-side and enforces authorization on every request.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import PatientFileCategory, PatientFileDeletionState


class PatientFileUploadMeta(BaseModel):
    """Form fields accompanying an upload.

    These are sent as multipart form fields alongside the bytes, not as JSON,
    because the bytes and their metadata must arrive in one request.
    """

    category: PatientFileCategory = PatientFileCategory.OTHER
    #: Optional encounter to attach the file to. Cross-checked against the
    #: path's ``patient_id`` so a file cannot be filed under two patients.
    encounter_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=1000)
    #: Display name as supplied by the client. Never used to build a path.
    original_filename: str = Field(min_length=1, max_length=255)


class PatientFileDeletionPublic(BaseModel):
    """Operator view of one physical-deletion job (Stage 3, finding A10).

    ``stored_filename`` is deliberately absent, as on ``PatientFilePublic``.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_file_id: uuid.UUID
    patient_id: uuid.UUID
    size_bytes: int
    sha256: str
    requested_by_id: uuid.UUID
    state: PatientFileDeletionState
    attempts: int
    last_error: str | None
    last_attempt_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PatientFilePublic(BaseModel):
    """Public representation of a patient file attachment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None

    category: PatientFileCategory
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    description: str | None

    uploaded_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
