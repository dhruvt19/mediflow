"""Cross-entity reference validation.

Three of the Phase 12 record modules (and every future one) need the same two
checks before they write anything:

* "this optional ``encounter_id`` really belongs to *this* patient", and
* "this ``*_by_id`` really names a usable active user".

Both are the kind of rule that is easy to copy and easy to get subtly
different the fourth time. Keeping them here makes the rule single-sourced and
gives it one place to be tested.

Both raise typed 400s (``InvalidEncounterReferenceError`` /
``InvalidUserReferenceError``) because a malformed *reference* is a bad
request, not a missing resource.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import InvalidEncounterReferenceError, InvalidUserReferenceError
from app.models.encounter import Encounter
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.user_repository import UserRepository


class ReferenceValidator:
    """Validates references from a request payload to existing entities."""

    def __init__(self, session: Session) -> None:
        self._encounters = EncounterRepository(session)
        self._users = UserRepository(session)

    def require_encounter_for_patient(
        self,
        encounter_id: uuid.UUID | None,
        *,
        patient_id: uuid.UUID,
        linked_by: User | None = None,
    ) -> Encounter | None:
        """Return the encounter, or ``None`` when no encounter was referenced.

        Raises when the id names no encounter *or* names an encounter belonging
        to a different patient. The second case matters more than the first: it
        is how a record gets filed under one patient while carrying another
        patient's encounter id, which would then surface in two charts.

        ``linked_by`` (AUD-045 / BE-22): a doctor may file a record only under
        a visit assigned to them - seeing a patient does not make another
        doctor's visit theirs to add to. Administrators may link any visit of
        the patient. The same 400 is returned for every refused reference, so
        the response does not reveal whose visit it was.
        """

        if encounter_id is None:
            return None
        encounter = self._encounters.get_by_id(encounter_id)
        refused = encounter is None or encounter.patient_id != patient_id
        if (
            not refused
            and encounter is not None
            and linked_by is not None
            and linked_by.role is UserRole.DOCTOR
            and encounter.assigned_doctor_id != linked_by.id
        ):
            refused = True
        if refused:
            raise InvalidEncounterReferenceError(
                "encounter_id must reference one of your encounters for this patient."
            )
        return encounter

    def require_active_user(
        self, user_id: uuid.UUID | None, *, role: UserRole | None = None
    ) -> User | None:
        """Return the user, or ``None`` when no user was referenced.

        Raises when the id names no user, names a deactivated one, or names a
        user who does not hold ``role``. An inactive user cannot be attributed
        new clinical work: an attribution to a closed account is not a record
        anyone can act on.
        """

        if user_id is None:
            return None
        user = self._users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise InvalidUserReferenceError("The referenced user must be an active user.")
        if role is not None and user.role is not role:
            raise InvalidUserReferenceError(
                f"The referenced user must have the '{role.value}' role."
            )
        return user
