"""Encounter management business logic.

Owns the encounter state machine and the access-scoping rule that every
downstream Phase 2 resource (intake, clinical documents) relies on:
a doctor may only act on an encounter where they are ``assigned_doctor_id``
(confirmed Phase 2 decision, Section 8). ``get_scoped_encounter`` is the
single choke point other services call through rather than re-implementing
this rule.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import (
    EncounterNotFoundError,
    InvalidEncounterReferenceError,
    InvalidStateTransitionError,
    PatientNotFoundError,
    PermissionDeniedError,
)
from app.models.encounter import Encounter
from app.models.enums import AuditAction, EncounterStatus, UserRole
from app.models.user import User
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.patient_repository import PatientRepository
from app.repositories.user_repository import UserRepository
from app.schemas.encounter import EncounterCreate
from app.services.audit_service import AuditService

# Explicit, centralized transition table — never scattered across route
# handlers (Phase 2 spec Section 11).
_ALLOWED_TRANSITIONS: dict[EncounterStatus, set[EncounterStatus]] = {
    EncounterStatus.SCHEDULED: {EncounterStatus.IN_PROGRESS, EncounterStatus.CANCELLED},
    EncounterStatus.IN_PROGRESS: {EncounterStatus.COMPLETED, EncounterStatus.CANCELLED},
    EncounterStatus.COMPLETED: set(),
    EncounterStatus.CANCELLED: set(),
}

# Encounter must be in one of these statuses to accept new intake/clinical
# document records — a closed-out encounter is no longer "active".
ACTIVE_ENCOUNTER_STATUSES = {EncounterStatus.SCHEDULED, EncounterStatus.IN_PROGRESS}


class EncounterService:
    """Use cases for creating, retrieving, and transitioning encounters.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves — see ``PatientService`` docstring for
    why (Phase 2 spec Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._encounters = EncounterRepository(session)
        self._patients = PatientRepository(session)
        self._users = UserRepository(session)
        self._audit = AuditService(session)

    def create_encounter(self, payload: EncounterCreate, *, current_user: User) -> Encounter:
        patient = self._patients.get_by_id(payload.patient_id)
        if patient is None:
            raise PatientNotFoundError()

        doctor = self._users.get_by_id(payload.assigned_doctor_id)
        if doctor is None or doctor.role is not UserRole.DOCTOR or not doctor.is_active:
            raise InvalidEncounterReferenceError(
                "assigned_doctor_id must reference an active user with the doctor role."
            )

        encounter = self._encounters.create(
            patient_id=payload.patient_id,
            assigned_doctor_id=payload.assigned_doctor_id,
            created_by_id=current_user.id,
            reason=payload.reason,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.ENCOUNTER_CREATED.value,
            entity_type="encounter",
            entity_id=encounter.id,
            metadata={"patient_id": str(patient.id), "assigned_doctor_id": str(doctor.id)},
        )
        return encounter

    def get_scoped_encounter(self, encounter_id: uuid.UUID, *, current_user: User) -> Encounter:
        """Fetch an encounter, enforcing doctor-assignment scoping.

        Admins may fetch any encounter; doctors only their own. Both a
        nonexistent encounter and an encounter that exists but isn't
        assigned to this doctor raise the same ``EncounterNotFoundError``.
        """

        if current_user.role is UserRole.ADMIN:
            encounter = self._encounters.get_by_id(encounter_id)
        else:
            encounter = self._encounters.get_by_id_for_doctor(encounter_id, current_user.id)

        if encounter is None:
            # The scoped lookup cannot tell "missing" from "not yours"; only the
            # second is an access denial worth auditing (AUD-007). The extra
            # lookup runs on every doctor miss, so both cases cost the same.
            if (
                current_user.role is not UserRole.ADMIN
                and self._encounters.get_by_id(encounter_id) is not None
            ):
                note_access_denied(
                    actor_id=current_user.id,
                    action=AuditAction.ENCOUNTER_ACCESS_DENIED,
                    entity_type="encounter",
                    entity_id=encounter_id,
                )
            raise EncounterNotFoundError()
        return encounter

    def transition_status(
        self, encounter_id: uuid.UUID, new_status: EncounterStatus, *, current_user: User
    ) -> Encounter:
        self.get_scoped_encounter(encounter_id, current_user=current_user)
        # Authorized above; now decide on the locked, current row (BE-16).
        encounter = self._encounters.lock_for_update(encounter_id)
        if encounter is None:
            raise EncounterNotFoundError()
        previous = encounter.status

        allowed = _ALLOWED_TRANSITIONS.get(previous, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition encounter from '{previous.value}' to '{new_status.value}'."
            )

        updated = self._encounters.update_status(encounter, new_status)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.ENCOUNTER_STATUS_CHANGED.value,
            entity_type="encounter",
            entity_id=encounter.id,
            # ``previous`` is captured before the update; reading
            # ``encounter.status`` here would record the new status (BE-10).
            metadata={"from": previous.value, "to": new_status.value},
        )
        return updated

    def list_encounters(
        self,
        *,
        limit: int,
        offset: int,
        current_user: User,
        patient_id: uuid.UUID | None = None,
        doctor_id: uuid.UUID | None = None,
        status: EncounterStatus | None = None,
    ) -> tuple[list[Encounter], int]:
        # A doctor can only ever list their own encounters, regardless of
        # what (if anything) they pass as doctor_id.
        effective_doctor_id = current_user.id if current_user.role is UserRole.DOCTOR else doctor_id
        return self._encounters.list_paginated(
            limit=limit,
            offset=offset,
            patient_id=patient_id,
            doctor_id=effective_doctor_id,
            status=status,
        )

    def list_patient_encounters(
        self,
        *,
        patient_id: uuid.UUID,
        current_user: User,
        status: EncounterStatus | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        limit: int,
    ) -> list[Encounter]:
        """List one patient's encounters under the existing role scope.

        Doctors are forced to their own assignment. Admins are not given a
        wider rule than ``list_encounters``. Callers that must hide the
        existence of an unrelated patient have to authorize the patient
        first (``PatientService.get_patient``); an empty list here only
        means the filters matched nothing the caller may already see.
        """

        if current_user.role is UserRole.ADMIN:
            doctor_id = None
        elif current_user.role is UserRole.DOCTOR:
            doctor_id = current_user.id
        else:
            raise PermissionDeniedError()

        return self._encounters.list_for_patient(
            patient_id=patient_id,
            doctor_id=doctor_id,
            status=status,
            created_from=created_from,
            created_to=created_to,
            limit=limit,
        )
