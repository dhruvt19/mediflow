"""Medication history business logic.

A patient's medication history is a **record of assertions**, not a
prescribing surface: nothing here orders, renews, substitutes, or checks a
dose. The service exists to keep those assertions structured, attributable,
scoped to the right patient, and internally consistent.

Authorization reuses the established boundary
(``app.services.patient_access``): an admin may work with any patient's
history, a doctor only a patient with whom they have a documented care
relationship. An unauthorized id raises the same ``PatientNotFoundError`` as a
missing one.

Every mutation records an audit event on the caller's existing transaction and
never commits — see ``PatientService`` for why services do not commit.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.access_audit import note_access_denied
from app.core.exceptions import (
    InvalidMedicationDataError,
    MedicationRecordNotFoundError,
    PermissionDeniedError,
)
from app.models.enums import AuditAction, MedicationStatus
from app.models.medication_record import MedicationRecord
from app.models.user import User
from app.repositories.medication_record_repository import MedicationRecordRepository
from app.schemas.medication_record import MedicationRecordCreate, MedicationRecordUpdate
from app.services.audit_service import AuditService
from app.services.optimistic_concurrency import require_expected_version, versioned_write
from app.services.patient_access import PatientAccessService
from app.services.record_ownership import may_edit_clinical_record
from app.services.reference_validation import ReferenceValidator


def validate_date_range(start_date: date | None, end_date: date | None) -> None:
    """Reject a course whose end precedes its start.

    Raised as a typed 400 rather than a Pydantic 422 because the rule is a
    domain rule (a medication course cannot run backwards), matching the
    established ``InvalidSchedulingDataError`` pattern. Both dates are
    optional and the rule only applies when both are present.
    """

    if start_date is not None and end_date is not None and end_date < start_date:
        raise InvalidMedicationDataError("end_date must not be before start_date.")


#: Fields an update may not clear. They are NOT NULL on the model, so an
#: explicit ``null`` would surface as a database constraint failure rather than
#: a useful answer; rejecting it here keeps the error a typed 400. Everything
#: else on the record is nullable and may legitimately be cleared.
_REQUIRED_FIELDS = frozenset({"name", "status"})


class MedicationService:
    """Use cases for recording and correcting a patient's medication history."""

    def authorize_patient(self, patient_id: uuid.UUID, *, current_user: User) -> None:
        """Check patient visibility without generating, mutating, or auditing."""
        self._access.require_read(patient_id, current_user=current_user)

    def __init__(self, session: Session) -> None:
        self._session = session
        self._records = MedicationRecordRepository(session)
        self._references = ReferenceValidator(session)
        self._access = PatientAccessService(session)
        self._audit = AuditService(session)

    def record_medication(
        self, payload: MedicationRecordCreate, *, current_user: User
    ) -> MedicationRecord:
        validate_date_range(payload.start_date, payload.end_date)
        self._access.require_read(payload.patient_id, current_user=current_user)
        self._references.require_encounter_for_patient(
            payload.encounter_id, patient_id=payload.patient_id, linked_by=current_user
        )
        self._references.require_active_user(payload.prescribed_by_id)

        record = self._records.create(
            patient_id=payload.patient_id,
            encounter_id=payload.encounter_id,
            name=payload.name.strip(),
            strength=_trimmed(payload.strength),
            dose=_trimmed(payload.dose),
            route=_trimmed(payload.route),
            frequency=_trimmed(payload.frequency),
            indication=_trimmed(payload.indication),
            status=payload.status,
            start_date=payload.start_date,
            end_date=payload.end_date,
            prescribed_by_id=payload.prescribed_by_id,
            notes=_trimmed(payload.notes),
            created_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.MEDICATION_RECORD_CREATED.value,
            entity_type="medication_record",
            entity_id=record.id,
            # The medication itself stays on the record (AUD-050): append-only
            # audit rows must reference clinical content, never copy it.
            metadata={
                "patient_id": str(payload.patient_id),
                "status": record.status.value,
            },
        )
        return record

    def update_medication(
        self,
        record_id: uuid.UUID,
        payload: MedicationRecordUpdate,
        *,
        current_user: User,
    ) -> MedicationRecord:
        record = self._get_editable(record_id, current_user=current_user)
        require_expected_version(record, payload.version)
        changes = payload.populated_fields()
        if not changes:
            return record

        for field in _REQUIRED_FIELDS & changes.keys():
            if changes[field] is None:
                raise InvalidMedicationDataError(f"'{field}' is required and cannot be cleared.")

        # Validate the *merged* dates: on a partial update neither the payload
        # nor the stored row alone can see the final pair.
        validate_date_range(
            changes.get("start_date", record.start_date),
            changes.get("end_date", record.end_date),
        )

        if "name" in changes:
            # Safe: a null `name` was rejected above.
            changes["name"] = changes["name"].strip()
        for field in ("strength", "dose", "route", "frequency", "indication", "notes"):
            if field in changes:
                changes[field] = _trimmed(changes[field])
        if changes.get("prescribed_by_id") is not None:
            self._references.require_active_user(changes["prescribed_by_id"])

        with versioned_write():
            updated = self._records.update(record, changes)
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.MEDICATION_RECORD_UPDATED.value,
            entity_type="medication_record",
            entity_id=updated.id,
            metadata={"patient_id": str(updated.patient_id), "changed": sorted(changes)},
        )
        return updated

    def _get_editable(self, record_id: uuid.UUID, *, current_user: User) -> MedicationRecord:
        """Return the record, but only to the clinician who recorded it or an admin.

        The same rule counselling records use (AUD-045): a doctor who can see a
        patient may read another clinician's medication entries but may not
        rewrite them. A 403, not a 404 - the caller has already proven they
        can see the record.
        """

        record = self._get_visible(record_id, current_user=current_user)
        if may_edit_clinical_record(current_user, recorded_by_id=record.created_by_id):
            return record
        raise PermissionDeniedError(
            "Only the clinician who recorded this medication entry, or an admin, may change it."
        )

    def get_medication(self, record_id: uuid.UUID, *, current_user: User) -> MedicationRecord:
        return self._get_visible(record_id, current_user=current_user)

    def list_medications(
        self,
        *,
        patient_id: uuid.UUID,
        limit: int,
        offset: int,
        current_user: User,
        status: MedicationStatus | None = None,
    ) -> tuple[list[MedicationRecord], int]:
        self._access.require_read(patient_id, current_user=current_user)
        return self._records.list_paginated(
            limit=limit, offset=offset, patient_id=patient_id, status=status
        )

    def _get_visible(self, record_id: uuid.UUID, *, current_user: User) -> MedicationRecord:
        record = self._records.get_by_id(record_id)
        if record is None:
            raise MedicationRecordNotFoundError()
        if not self._access.may_read(record.patient_id, current_user=current_user):
            # Same shape as "does not exist": never confirm that an
            # unauthorized id names a real record. Audited (AUD-007).
            note_access_denied(
                actor_id=current_user.id,
                action=AuditAction.MEDICATION_RECORD_ACCESS_DENIED,
                entity_type="medication_record",
                entity_id=record.id,
            )
            raise MedicationRecordNotFoundError()
        return record


def _trimmed(value: str | None) -> str | None:
    """Normalize an optional free-text field: trimmed, and ``None`` when empty.

    Storing an empty string and storing ``None`` are the same fact to a reader
    but different facts to a query; normalizing here keeps ``NULL`` meaning
    "not recorded" everywhere.
    """

    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
