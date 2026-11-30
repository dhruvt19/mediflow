"""Map a completed interview onto the visit's intake record (explicit transfer, R8).

:func:`structured_fields_from_session` is the field mapping;
:class:`IntakeTransfer` writes it onto the visit once the intake service has
authorized the interview and the encounter.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.exceptions import ConcurrentModificationError, InvalidIntakeStateError
from app.models.encounter import Encounter
from app.models.enums import AuditAction
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.repositories.patient_intake_session_repository import (
    PatientIntakeSessionRepository,
)
from app.schemas.patient_intake import TransferIntakeToEncounterResponse
from app.services.audit_service import AuditService
from app.services.intake_service import REQUIRED_INTAKE_FIELDS, _compute_validation_status
from app.services.intake_state_codec import IntakeStateCodec

__all__ = ["TRANSFERRED_FIELDS", "IntakeTransfer", "structured_fields_from_session"]

#: Interview field -> intake-record field. Every answered field reaches the
#: visit: onset, duration, other symptoms and concerns used to be collected and
#: then dropped, so the documentation draft could never mention them.
TRANSFERRED_FIELDS: tuple[tuple[str, str], ...] = (
    ("symptom_onset", "symptom_onset"),
    ("symptom_duration", "symptom_duration"),
    ("associated_symptoms", "associated_symptoms"),
    ("known_allergies", "allergies"),
    ("current_medications", "current_medications"),
    ("patient_concerns", "patient_concerns"),
)


def structured_fields_from_session(state: dict[str, Any]) -> dict[str, object]:
    """Map interview ``known_information`` onto IntakeRecord ``structured_fields``."""

    known = dict(state.get("known_information") or {})
    symptom = dict(known.get("symptom_intake") or {})
    fields: dict[str, object] = {}
    concern = symptom.get("chief_concern") or known.get("chief_concern")
    if isinstance(concern, str) and concern.strip():
        fields["chief_complaint"] = concern.strip()
    for source, target in TRANSFERRED_FIELDS:
        value = known.get(source)
        if isinstance(value, list | tuple) and all(isinstance(item, str) for item in value):
            value = ", ".join(item.strip() for item in value if item.strip())
        if isinstance(value, str) and value.strip():
            fields[target] = value.strip()
    return fields


class IntakeTransfer:
    """Create a visit's IntakeRecord from a completed interview, at most once."""

    def __init__(
        self,
        *,
        sessions: PatientIntakeSessionRepository,
        intake_records: IntakeRecordRepository,
        audit: AuditService,
        codec: IntakeStateCodec,
    ) -> None:
        self._sessions = sessions
        self._intake_records = intake_records
        self._audit = audit
        self._codec = codec

    def transfer(
        self,
        record: PatientIntakeSession,
        encounter_id: uuid.UUID,
        encounter: Encounter,
        *,
        patient_id: uuid.UUID,
        current_user: User,
    ) -> TransferIntakeToEncounterResponse:
        """Transfer ``record`` onto ``encounter``, or replay an earlier transfer.

        The caller has authorized both, and checked that the interview is
        completed and that the active encounter belongs to its patient,
        ``patient_id``.
        Replaying the same transfer returns the prior IntakeRecord without
        creating a second row.
        """

        state = dict(record.state)
        prior_id = state.get("transferred_intake_record_id")
        if record.encounter_id is not None and record.encounter_id != encounter_id:
            raise InvalidIntakeStateError(
                "This interview was already transferred to a different encounter."
            )
        if record.encounter_id == encounter_id and isinstance(prior_id, str) and prior_id:
            existing = self._intake_records.get_by_id(uuid.UUID(prior_id))
            if existing is not None and existing.encounter_id == encounter_id:
                return TransferIntakeToEncounterResponse(
                    session_id=record.id,
                    encounter_id=encounter_id,
                    intake_record_id=existing.id,
                    patient_id=patient_id,
                    replayed=True,
                    view=self._codec.view(record),
                )

        _, total = self._intake_records.list_for_encounter(encounter_id, limit=1, offset=0)
        if total > 0:
            raise InvalidIntakeStateError(
                "The encounter already has an intake record; refusing a duplicate transfer."
            )

        structured = structured_fields_from_session(state)
        if not REQUIRED_INTAKE_FIELDS.issubset(
            {key for key, value in structured.items() if str(value).strip()}
        ):
            raise InvalidIntakeStateError(
                "The completed interview does not contain a chief complaint to transfer."
            )
        validation_status = _compute_validation_status(structured)
        intake = self._intake_records.create(
            encounter_id=encounter.id,
            structured_fields=structured,
            validation_status=validation_status,
            recorded_by_id=current_user.id,
        )
        state["transferred_intake_record_id"] = str(intake.id)
        state["transferred_encounter_id"] = str(encounter.id)
        expected_version = record.version
        updated = self._sessions.update(
            record,
            expected_version=expected_version,
            state=state,
            encounter_id=encounter.id,
        )
        if not updated:
            raise ConcurrentModificationError(
                "This intake session was modified by another request. Reload and try again."
            )
        record.version = expected_version + 1
        record.state = state
        record.encounter_id = encounter.id
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_RECORD_CREATED.value,
            entity_type="intake_record",
            entity_id=intake.id,
            metadata={
                "encounter_id": str(encounter.id),
                "validation_status": validation_status.value,
                "source": "interview_transfer",
                "intake_session_id": str(record.id),
            },
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_SESSION_TRANSFERRED_TO_ENCOUNTER.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={
                "encounter_id": str(encounter.id),
                "intake_record_id": str(intake.id),
                "patient_id": str(record.patient_id),
            },
        )
        return TransferIntakeToEncounterResponse(
            session_id=record.id,
            encounter_id=encounter.id,
            intake_record_id=intake.id,
            patient_id=patient_id,
            replayed=False,
            view=self._codec.view(record),
        )
