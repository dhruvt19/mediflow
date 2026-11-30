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

Phase 12 adds :meth:`require_read`, which bundles the "does it exist" lookup
and the visibility check into the one call every patient-scoped feature needs,
so the four new record modules cannot each spell the rule slightly
differently. :meth:`may_read` is unchanged and existing callers are
unaffected.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import PatientNotFoundError
from app.models.appointment import Appointment
from app.models.encounter import Encounter
from app.models.enums import AppointmentStatus, AuditAction, UserRole
from app.models.patient import Patient
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.patient_repository import PatientRepository


class PatientAccessService:
    """Authorization for patient-scoped clinical reads."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._patients = PatientRepository(session)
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

    def require_read(self, patient_id: uuid.UUID, *, current_user: User) -> Patient:
        """Return the patient, or raise ``PatientNotFoundError``.

        Raises the same 404 whether the patient does not exist or the caller
        simply may not see it — the two cases are deliberately
        indistinguishable to a client.
        """

        patient = self._patients.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundError()
        if not self.may_read(patient_id, current_user=current_user):
            # Audited as an out-of-scope denial (AUD-007); the 404 is unchanged.
            note_access_denied(
                actor_id=current_user.id,
                action=AuditAction.PATIENT_ACCESS_DENIED,
                entity_type="patient",
                entity_id=patient_id,
            )
            raise PatientNotFoundError()
        return patient

    def readable_patients(
        self, patient_ids: Sequence[uuid.UUID], *, current_user: User
    ) -> list[Patient]:
        """The given patients this caller may read, in one query (AUD-044).

        The same rule as :meth:`may_read`, expressed as SQL so a page of N
        rows costs one query, not N access checks. Patients the caller may not
        read are simply absent - indistinguishable from ids that do not exist.
        """

        if not patient_ids:
            return []
        statement = select(Patient).where(Patient.id.in_(patient_ids))
        if current_user.role is not UserRole.ADMIN:
            assigned = exists().where(
                Encounter.patient_id == Patient.id,
                Encounter.assigned_doctor_id == current_user.id,
            )
            booked = exists().where(
                Appointment.patient_id == Patient.id,
                Appointment.doctor_id == current_user.id,
                Appointment.status != AppointmentStatus.CANCELLED,
            )
            statement = statement.where(or_(assigned, booked))
        return list(self._session.scalars(statement.order_by(Patient.last_name, Patient.id)))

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
