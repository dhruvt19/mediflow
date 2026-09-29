"""Shared patient-scoped authorization (Phase 11B).

One predicate decides whether a clinician may read a patient's clinical
context. Before this module existed the rule lived privately inside
``PatientHistoryService``; Phase 11B adds a second consumer (pre-visit
summaries) and duplicating an authorization rule is how the two drift apart.

The rule is unchanged and is the established MediFlow boundary:

* an **admin** may read any patient;
* a **doctor** may read only a patient with whom they have a *documented care
  relationship* - an assigned encounter (the Phase 2 rule) or a non-cancelled
  appointment (the relationship the appointment/intake workflow is built on).

Callers must invoke this **before** retrieving anything. When access is denied
the caller must raise the same ``PatientNotFoundError`` it would raise for a
nonexistent patient, so an unauthorized id is indistinguishable from one that
does not exist.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.enums import UserRole
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.encounter_repository import EncounterRepository


class PatientAccessService:
    """Authorization for patient-scoped clinical reads."""

    def __init__(self, session: Session) -> None:
        self._encounters = EncounterRepository(session)
        self._appointments = AppointmentRepository(session)

    def may_read(self, patient_id: uuid.UUID, *, current_user: User) -> bool:
        """True when ``current_user`` may read this patient's clinical context.

        Authorization is a pure decision about *this* caller and *this*
        patient; it never depends on what was already retrieved.
        """

        if current_user.role is UserRole.ADMIN:
            return True
        return self.has_care_relationship(patient_id, doctor_id=current_user.id)

    def has_care_relationship(self, patient_id: uuid.UUID, *, doctor_id: uuid.UUID) -> bool:
        """True when this doctor has a documented relationship with the patient.

        Either an assigned encounter - the established Phase 2 rule, unchanged -
        or a non-cancelled appointment with the patient.
        """

        return self._encounters.exists_assigned_encounter(
            patient_id=patient_id, doctor_id=doctor_id
        ) or self._appointments.exists_appointment_for_patient(
            patient_id=patient_id, doctor_id=doctor_id
        )
