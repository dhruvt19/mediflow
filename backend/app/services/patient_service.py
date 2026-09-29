"""Patient management business logic.

Access scoping (confirmed Phase 2 decision, Section 8/17): an admin may
access any patient. A doctor may only access a patient they share at least
one assigned encounter with — enforced here via
``EncounterRepository.exists_assigned_encounter`` rather than trusting the
caller. A doctor requesting an unrelated patient gets the same
``PatientNotFoundError`` (404) as a nonexistent patient id.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import DuplicatePatientError, PatientNotFoundError
from app.models.enums import AuditAction, UserRole
from app.models.patient import Patient
from app.models.user import User
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient import PatientCreate, PatientUpdate
from app.schemas.patient_intake import PatientIdentity
from app.services.audit_service import AuditService
from app.services.patient_matching_service import PatientMatchingService


class PatientService:
    """Use cases for creating, retrieving, updating, and listing patients.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods deliberately do NOT
    call ``session.commit()`` themselves. The commit is owned by the
    caller's outer boundary (the API layer, via
    ``IdempotencyService.run``) so that the idempotency-key placeholder,
    the domain mutation, and the audit event all commit — or roll back —
    as a single atomic unit (Phase 2 spec Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._patients = PatientRepository(session)
        self._encounters = EncounterRepository(session)
        self._matching = PatientMatchingService(session)
        self._audit = AuditService(session)

    def create_patient(self, payload: PatientCreate, *, current_user: User) -> Patient:
        """Register a patient, serialized against concurrent registration.

        Phase 11A hardening (closure item 3): this endpoint previously created
        a row unconditionally, so a patient registered here while the intake
        workflow registered the same person would produce two records. The
        canonical-identity advisory lock is now taken *before* the duplicate
        check, exactly as in ``PatientIntakeService.register_patient``, so
        concurrent creation through either endpoint cannot produce duplicate
        patients.

        Policy difference from intake: this is an explicit administrative
        creation, so an existing identity is a **conflict** (409) rather than
        something to silently resolve to.
        """

        self._patients.acquire_identity_lock(
            last_name=payload.last_name,
            date_of_birth=payload.date_of_birth,
            phone_number=payload.phone_number,
        )
        if self._matching.find_confirmed_duplicates(
            PatientIdentity(
                first_name=payload.first_name,
                last_name=payload.last_name,
                date_of_birth=payload.date_of_birth,
                phone_number=payload.phone_number,
                email=payload.email,
            )
        ):
            raise DuplicatePatientError("A patient with these identifying details already exists.")

        patient = self._patients.create(
            first_name=payload.first_name,
            last_name=payload.last_name,
            date_of_birth=payload.date_of_birth,
            sex=payload.sex,
            phone_number=payload.phone_number,
            email=payload.email,
            address=payload.address,
            created_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_CREATED.value,
            entity_type="patient",
            entity_id=patient.id,
            metadata={"last_name": patient.last_name},
        )
        return patient

    def get_patient(self, patient_id: uuid.UUID, *, current_user: User) -> Patient:
        patient = self._patients.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundError()

        if current_user.role is UserRole.DOCTOR:
            has_access = self._encounters.exists_assigned_encounter(
                patient_id=patient_id, doctor_id=current_user.id
            )
            if not has_access:
                # Same error/shape as "does not exist" — see module docstring.
                raise PatientNotFoundError()

        return patient

    def update_patient(
        self, patient_id: uuid.UUID, payload: PatientUpdate, *, current_user: User
    ) -> Patient:
        patient = self._patients.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundError()

        updated = self._patients.update(
            patient,
            first_name=payload.first_name,
            last_name=payload.last_name,
            date_of_birth=payload.date_of_birth,
            sex=payload.sex,
            phone_number=payload.phone_number,
            email=payload.email,
            address=payload.address,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_UPDATED.value,
            entity_type="patient",
            entity_id=patient.id,
            metadata={"fields_updated": list(payload.model_dump(exclude_none=True).keys())},
        )
        return updated

    def list_patients(
        self, *, limit: int, offset: int, search: str | None
    ) -> tuple[list[Patient], int]:
        return self._patients.list_paginated(limit=limit, offset=offset, search=search)
