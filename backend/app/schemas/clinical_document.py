"""Clinical document API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ClinicalDocumentStatus, ClinicalDocumentType
from app.schemas.resource_budgets import ClinicalDocumentContent


class ClinicalDocumentCreate(BaseModel):
    """Payload for manually authoring a new clinical document (doctor-only)."""

    document_type: ClinicalDocumentType
    content: ClinicalDocumentContent


class ClinicalDocumentUpdate(BaseModel):
    """Payload for editing document content while it is still ``drafted``.

    ``version`` must match the document's current version — the caller's
    optimistic-concurrency token (Phase 2 spec Section 11).
    """

    content: ClinicalDocumentContent
    version: int = Field(ge=1)


class ClinicalDocumentTransition(BaseModel):
    """Payload for a state transition that carries no extra data
    (submit-for-review, finalize, reopen)."""

    version: int = Field(ge=1)


class ClinicalDocumentReject(BaseModel):
    """Payload for rejecting a document.

    ``reason`` is required and must be non-empty (Phase 2 spec Section 12:
    "an empty rejection reason defeats the purpose of capturing it").
    """

    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000)


class ClinicalDocumentPublic(BaseModel):
    """Public representation of a clinical document."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    encounter_id: uuid.UUID
    document_type: ClinicalDocumentType
    status: ClinicalDocumentStatus
    content: str
    version: int
    rejection_reason: str | None
    authored_by_id: uuid.UUID
    reviewed_by_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
