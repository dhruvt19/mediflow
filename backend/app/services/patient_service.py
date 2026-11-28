"""Patient management business logic.

Access scoping: reads go through the single patient-access policy,
:class:`app.services.patient_access.PatientAccessService` (AUD-024). An admin
may read any patient; a doctor only a patient with a documented care
relationship (an assigned encounter or a non-cancelled appointment). A doctor
requesting an unrelated patient gets the same ``PatientNotFoundError`` (404)
as a nonexistent patient id. Before AUD-024 this method applied a narrower,
encounter-only copy of the rule, so the same doctor could read a patient's
history and records but not the patient itself.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import (
    DuplicatePatientError,
    InvalidPatientDataError,
    PatientNotFoundError,
)
from app.models.enums import AuditAction
from app.models.patient import Patient
from app.models.user import User
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient import PatientCreate, PatientUpdate
from app.schemas.patient_intake import PatientIdentity
from app.services.audit_service import AuditService
from app.services.optimistic_concurrency import require_expected_version, versioned_write
from app.services.patient_access import PatientAccessService
from app.services.patient_matching_service import PatientMatchingService

#: Fields every patient must keep; an update may change but never clear them.
_REQUIRED_PATIENT_FIELDS = frozenset(
    {"first_name", "last_name", "date_of_birth", "sex", "phone_number"}
)
#: Fields that identify a patient; changing one re-runs the duplicate check.
_IDENTITY_FIELDS = frozenset({"first_name", "last_name", "date_of_birth", "phone_number", "email"})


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
        self._access = PatientAccessService(session)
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
        )
        return patient

    def get_patient(self, patient_id: uuid.UUID, *, current_user: User) -> Patient:
        """Return the patient if ``current_user`` may read it (one policy, AUD-024).

        Missing and out-of-scope patients raise the same ``PatientNotFoundError``;
        an out-of-scope read is audited as an access denial by the policy.
        """

        return self._access.require_read(patient_id, current_user=current_user)

    def update_patient(
        self, patient_id: uuid.UUID, payload: PatientUpdate, *, current_user: User
    ) -> Patient:
        """Apply a partial update (AUD-045) made against ``payload.version`` (AUD-050).

        Omitted fields are untouched; an explicit ``null`` clears an optional
        field; required fields cannot be cleared. A change to the identifying
        fields is re-checked against existing patients, as on creation, so an
        edit cannot turn one patient into a duplicate of another.
        """

        patient = self._patients.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundError()
        require_expected_version(patient, payload.version)

        changes = payload.populated_fields()
        cleared_required = sorted(
            field
            for field in _REQUIRED_PATIENT_FIELDS
            if field in changes and changes[field] is None
        )
        if cleared_required:
            raise InvalidPatientDataError(
                f"Required fields cannot be cleared: {', '.join(cleared_required)}."
            )
        if not changes:
            return patient
        if _IDENTITY_FIELDS & changes.keys():
            self._refuse_duplicate_identity(patient, changes)

        with versioned_write():
            updated = self._patients.update(patient, changes)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_UPDATED.value,
            entity_type="patient",
            entity_id=patient.id,
            metadata={"fields_updated": sorted(changes)},
        )
        return updated

    def _refuse_duplicate_identity(self, patient: Patient, changes: dict[str, Any]) -> None:
        identity = PatientIdentity(
            first_name=changes.get("first_name", patient.first_name),
            last_name=changes.get("last_name", patient.last_name),
            date_of_birth=changes.get("date_of_birth", patient.date_of_birth),
            phone_number=changes.get("phone_number", patient.phone_number),
            email=changes.get("email", patient.email),
        )
        self._patients.acquire_identity_lock(
            last_name=identity.last_name,
            date_of_birth=identity.date_of_birth,
            phone_number=identity.phone_number,
        )
        duplicates = [
            match
            for match in self._matching.find_confirmed_duplicates(identity)
            if match.id != patient.id
        ]
        if duplicates:
            raise DuplicatePatientError("Another patient already has these identifying details.")

    def lookup_names(self, patient_ids: list[uuid.UUID], *, current_user: User) -> list[Patient]:
        """The readable subset of ``patient_ids`` (one policy, one query)."""

        return self._access.readable_patients(
            list(dict.fromkeys(patient_ids)), current_user=current_user
        )

    def list_patients(
        self, *, limit: int, offset: int, search: str | None
    ) -> tuple[list[Patient], int]:
        return self._patients.list_paginated(limit=limit, offset=offset, search=search)
