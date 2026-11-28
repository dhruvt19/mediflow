"""Counselling session API schemas.

A counselling session is recorded as a dated, attributable event. Nothing in
these schemas lets MediFlow derive, infer or fill in what was discussed or how
well it was understood — every field is something a human stated.

The one semantic rule ("a flagged follow-up must say what to follow up on") is
enforced by ``CounsellingSessionService``, which can see the merged state of a
partial update, and raises a typed 400 rather than a generic 422.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import CounsellingCategory, CounsellingFormat, CounsellingOutcome

#: Upper bound on a recorded session length. A counselling conversation longer
#: than a day is a data-entry error, not a real session.
MAX_DURATION_MINUTES = 1440


class CounsellingSessionCreate(BaseModel):
    """Payload for recording a counselling session."""

    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None

    topic: str = Field(min_length=1, max_length=255)
    category: CounsellingCategory
    format: CounsellingFormat

    session_date: datetime
    duration_minutes: int | None = Field(default=None, ge=1, le=MAX_DURATION_MINUTES)

    counsellor_id: uuid.UUID

    summary: str = Field(min_length=1, max_length=4000)
    understanding: CounsellingOutcome
    materials_provided: str | None = Field(default=None, max_length=1000)

    follow_up_required: bool = False
    follow_up_notes: str | None = Field(default=None, max_length=2000)


class CounsellingSessionUpdate(BaseModel):
    """Payload for correcting a recorded counselling session.

    Partial by design; :meth:`populated_fields` returns only what the caller
    actually sent so a partial update can never blank an existing value.
    """

    #: The version this edit was made against (AUD-050); a stale one is a 409.
    version: int = Field(ge=1)
    topic: str | None = Field(default=None, min_length=1, max_length=255)
    category: CounsellingCategory | None = None
    format: CounsellingFormat | None = None

    session_date: datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=MAX_DURATION_MINUTES)

    counsellor_id: uuid.UUID | None = None

    summary: str | None = Field(default=None, min_length=1, max_length=4000)
    understanding: CounsellingOutcome | None = None
    materials_provided: str | None = Field(default=None, max_length=1000)

    follow_up_required: bool | None = None
    follow_up_notes: str | None = Field(default=None, max_length=2000)

    def populated_fields(self) -> dict[str, Any]:
        """Only the fields the caller actually sent.

        ``exclude_unset`` (rather than ``exclude_none``) is what makes this a
        true partial update: an explicit ``null`` is a request to clear a
        field, while an omitted field is a request to leave it alone.
        """

        return self.model_dump(exclude_unset=True, exclude={"version"})


class CounsellingSessionPublic(BaseModel):
    """Public representation of one counselling session."""

    model_config = ConfigDict(from_attributes=True)

    version: int
    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None

    topic: str
    category: CounsellingCategory
    format: CounsellingFormat

    session_date: datetime
    duration_minutes: int | None

    counsellor_id: uuid.UUID

    summary: str
    understanding: CounsellingOutcome
    materials_provided: str | None

    follow_up_required: bool
    follow_up_notes: str | None

    recorded_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
