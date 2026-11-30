"""One rule for every record that links to a visit (AUD-013).

An appointment, clinical proposal or pre-visit summary may name the visit it
belongs to. That visit must exist and belong to the same patient: a foreign visit
used to be accepted, and a missing one reached the foreign key as an HTTP 500.

Callers check patient access first, so an unauthorized caller learns nothing
about the visit.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import InvalidEncounterReferenceError
from app.repositories.encounter_repository import EncounterRepository


def require_patient_encounter(
    session: Session, encounter_id: uuid.UUID | None, *, patient_id: uuid.UUID
) -> None:
    """Raise ``InvalidEncounterReferenceError`` unless the visit is this patient's."""

    if encounter_id is None:
        return
    encounter = EncounterRepository(session).get_by_id(encounter_id)
    if encounter is None or encounter.patient_id != patient_id:
        raise InvalidEncounterReferenceError(
            "encounter_id must reference an existing visit of the same patient."
        )
