"""Medication record API schemas.

Medication history is structured here: ``name``, ``strength``, ``dose``,
``route`` and ``frequency`` are separate fields rather than one free-text
string, so a chart can list "all active medications" or "everything containing
metformin" without parsing prose.

Everything is optional except the medication name, deliberately: a real history
entry is frequently partial ("metformin 500 mg, started years ago"), and
inventing the missing pieces would turn a record into a guess.

Semantic rules that need to see more than one field (e.g. "a course cannot end
before it starts") are enforced by ``MedicationService`` as typed 400s, matching
the established ``InvalidSchedulingDataError`` pattern rather than surfacing as
a generic 422.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MedicationStatus


class MedicationRecordCreate(BaseModel):
    """Payload for adding a medication to a patient's history."""

    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None = None

    name: str = Field(min_length=1, max_length=255)
    strength: str | None = Field(default=None, max_length=100)
    dose: str | None = Field(default=None, max_length=255)
    route: str | None = Field(default=None, max_length=50)
    frequency: str | None = Field(default=None, max_length=100)
    indication: str | None = Field(default=None, max_length=500)

    status: MedicationStatus = MedicationStatus.ACTIVE
    start_date: date | None = None
    end_date: date | None = None

    prescribed_by_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class MedicationRecordUpdate(BaseModel):
    """Payload for correcting an entry in a patient's medication history.

    Partial by design: a correction typically touches one field (a status, an
    end date) and must not be able to blank out the rest of the record. Use
    :meth:`populated_fields` to see only what the caller actually sent.
    """

    #: The version this edit was made against (AUD-050); a stale one is a 409.
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    strength: str | None = Field(default=None, max_length=100)
    dose: str | None = Field(default=None, max_length=255)
    route: str | None = Field(default=None, max_length=50)
    frequency: str | None = Field(default=None, max_length=100)
    indication: str | None = Field(default=None, max_length=500)

    status: MedicationStatus | None = None
    start_date: date | None = None
    end_date: date | None = None

    prescribed_by_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)

    def populated_fields(self) -> dict[str, Any]:
        """Only the fields the caller actually sent.

        ``exclude_unset`` (rather than ``exclude_none``) is what makes this a
        true partial update: an explicit ``null`` is a request to clear a
        field, while an omitted field is a request to leave it alone.
        """

        return self.model_dump(exclude_unset=True, exclude={"version"})


class MedicationRecordPublic(BaseModel):
    """Public representation of one medication history entry."""

    model_config = ConfigDict(from_attributes=True)

    version: int
    id: uuid.UUID
    patient_id: uuid.UUID
    encounter_id: uuid.UUID | None

    name: str
    strength: str | None
    dose: str | None
    route: str | None
    frequency: str | None
    indication: str | None

    status: MedicationStatus
    start_date: date | None
    end_date: date | None

    prescribed_by_id: uuid.UUID | None
    notes: str | None

    created_by_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
