"""Manual intake record business logic.

Phase 2 intake is entered manually (no OCR/NLP/LLM). The only "validation"
performed here is a deterministic required-field completeness check —
there is no extraction/inference of any kind.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import IntakeRecordNotFoundError, InvalidStateTransitionError
from app.models.enums import AuditAction, IntakeValidationStatus
from app.models.intake_record import IntakeRecord
from app.models.user import User
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.schemas.intake_record import IntakeRecordCreate, IntakeRecordUpdate
from app.services.audit_service import AuditService
from app.services.encounter_service import ACTIVE_ENCOUNTER_STATUSES, EncounterService
from app.services.optimistic_concurrency import require_expected_version, versioned_write

# The minimum set of keys that must be present (and non-empty) in
# structured_fields for an intake record to be considered "complete".
REQUIRED_INTAKE_FIELDS = {"chief_complaint"}


def _compute_validation_status(structured_fields: dict[str, Any]) -> IntakeValidationStatus:
    for field_name in REQUIRED_INTAKE_FIELDS:
        value = structured_fields.get(field_name)
        if value is None or (isinstance(value, str) and not value.strip()):
            return IntakeValidationStatus.INCOMPLETE
    return IntakeValidationStatus.COMPLETE


class IntakeService:
    """Use cases for creating, retrieving, and updating intake records.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do NOT call
    ``session.commit()`` themselves — see ``PatientService`` docstring for
    why (Phase 2 spec Sections 15 and 18).
    """

    def __init__(self, session: Session) -> None:
        self._session = session
        self._intake_records = IntakeRecordRepository(session)
        self._encounters = EncounterService(session)
        self._audit = AuditService(session)

    def create_intake_record(
        self, encounter_id: uuid.UUID, payload: IntakeRecordCreate, *, current_user: User
    ) -> IntakeRecord:
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            # NOT a not-found case (the encounter exists and is visible to
            # this user) — this is a business-rule/state conflict, so it
            # must map to 409, consistent with
            # ClinicalDocumentService.create_document's identical check.
            raise InvalidStateTransitionError(
                "Intake cannot be recorded for a completed or cancelled encounter."
            )

        validation_status = _compute_validation_status(payload.structured_fields)
        record = self._intake_records.create(
            encounter_id=encounter.id,
            structured_fields=payload.structured_fields,
            validation_status=validation_status,
            recorded_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_RECORD_CREATED.value,
            entity_type="intake_record",
            entity_id=record.id,
            metadata={
                "encounter_id": str(encounter.id),
                "validation_status": validation_status.value,
            },
        )
        return record

    def get_intake_record(
        self, encounter_id: uuid.UUID, intake_id: uuid.UUID, *, current_user: User
    ) -> IntakeRecord:
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        record = self._intake_records.get_by_id(intake_id)
        if record is None or record.encounter_id != encounter_id:
            raise IntakeRecordNotFoundError()
        return record

    def update_intake_record(
        self,
        encounter_id: uuid.UUID,
        intake_id: uuid.UUID,
        payload: IntakeRecordUpdate,
        *,
        current_user: User,
    ) -> IntakeRecord:
        encounter = self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        if encounter.status not in ACTIVE_ENCOUNTER_STATUSES:
            raise InvalidStateTransitionError(
                "Intake cannot be edited for a completed or cancelled encounter."
            )

        record = self._intake_records.get_by_id(intake_id)
        if record is None or record.encounter_id != encounter_id:
            raise IntakeRecordNotFoundError()
        require_expected_version(record, payload.version)

        validation_status = _compute_validation_status(payload.structured_fields)
        with versioned_write():
            updated = self._intake_records.update(
                record,
                structured_fields=payload.structured_fields,
                validation_status=validation_status,
            )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_RECORD_UPDATED.value,
            entity_type="intake_record",
            entity_id=record.id,
            metadata={"validation_status": validation_status.value},
        )
        return updated

    def list_intake_records(
        self, encounter_id: uuid.UUID, *, limit: int, offset: int, current_user: User
    ) -> tuple[list[IntakeRecord], int]:
        self._encounters.get_scoped_encounter(encounter_id, current_user=current_user)
        return self._intake_records.list_for_encounter(encounter_id, limit=limit, offset=offset)
