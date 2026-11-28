"""Patient registration and demographics during intake (Phase 11A, step 2).

A patient record is created only once required demographics are present, and
never twice for the same person (P0-3). A returning patient's demographics are
corrected in place, audited, and never move the interview backwards.
"""

from __future__ import annotations

import uuid

from app.core.exceptions import DuplicatePatientError, PatientNotFoundError
from app.core.logging import get_logger
from app.models.enums import AuditAction, PatientIntakeSessionStatus
from app.models.patient import Patient
from app.models.user import User
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient_intake import Demographics, IntakeStateView, PatientIdentity
from app.services.audit_service import AuditService
from app.services.intake_session_store import IntakeSessionStore
from app.services.intake_state_codec import IntakeStateCodec
from app.services.patient_matching_service import PatientMatchingService

__all__ = ["IntakePatientRegistration"]

logger = get_logger(__name__)


class IntakePatientRegistration:
    """Register the interviewed patient, or correct a returning one's details."""

    def __init__(
        self,
        *,
        store: IntakeSessionStore,
        codec: IntakeStateCodec,
        patients: PatientRepository,
        matching: PatientMatchingService,
        audit: AuditService,
    ) -> None:
        self._store = store
        self._codec = codec
        self._patients = patients
        self._matching = matching
        self._audit = audit

    def register(self, demographics: Demographics, *, current_user: User) -> tuple[Patient, str]:
        """Create the patient for ``demographics``, or resolve to an existing one.

        Concurrency (P0-3): a transaction-scoped advisory lock on the canonical
        identity key is taken *before* the duplicate check, so two concurrent
        registrations of the same person cannot both pass the check-then-act
        window. The second request resolves to the patient the first one
        created instead of producing a second row.

        Returns the patient and how it was obtained: ``"created"`` or
        ``"reused"``.
        """

        identity = PatientIdentity(
            first_name=demographics.first_name,
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            phone_number=demographics.phone_number,
            email=demographics.email,
        )
        self._patients.acquire_identity_lock(
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            phone_number=demographics.phone_number,
        )

        duplicates = self._matching.find_confirmed_duplicates(identity)
        if len(duplicates) == 1:
            # The same person is already registered - resolve to that record
            # instead of creating a second one.
            logger.info(
                "registration resolved to an existing patient (patient_id=%s)", duplicates[0].id
            )
            return duplicates[0], "reused"
        if len(duplicates) > 1:
            raise DuplicatePatientError(
                "More than one existing patient has these identifying details; "
                "manual resolution is required before registration."
            )

        patient = self._patients.create(
            first_name=demographics.first_name,
            last_name=demographics.last_name,
            date_of_birth=demographics.date_of_birth,
            sex=demographics.sex,
            phone_number=demographics.phone_number,
            email=demographics.email,
            address=demographics.address,
            created_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PATIENT_CREATED.value,
            entity_type="patient",
            entity_id=patient.id,
        )
        return patient, "created"

    def collect_demographics(
        self,
        session_id: uuid.UUID,
        demographics: Demographics,
        *,
        current_user: User,
    ) -> IntakeStateView:
        """Create the patient record, or correct an existing one.

        A new patient is created only here, once required demographics are
        present. A returning patient's demographics are updated in place and
        audited with the fields that actually changed.
        """

        record = self._store.get_scoped(session_id, current_user=current_user)
        expected_version = record.version
        state = dict(record.state)
        if record.patient_id is None:
            prior: dict[str, object] = {}
            patient, origin = self.register(demographics, current_user=current_user)
            target = PatientIntakeSessionStatus.NEEDS_SYMPTOMS
        else:
            existing = self._patients.get_by_id(record.patient_id)
            if existing is None:
                raise PatientNotFoundError()
            prior = self._codec.demographic_snapshot(existing)
            patient = self._patients.update(
                existing,
                {
                    "first_name": demographics.first_name,
                    "last_name": demographics.last_name,
                    "date_of_birth": demographics.date_of_birth,
                    "sex": demographics.sex,
                    "phone_number": demographics.phone_number,
                    "email": demographics.email,
                    "address": demographics.address,
                },
            )
            origin = "updated"
            self._audit.record(
                actor_id=current_user.id,
                action=AuditAction.PATIENT_UPDATED.value,
                entity_type="patient",
                entity_id=patient.id,
                metadata={"source": "intake_demographics_review"},
            )
            # A demographics correction never moves the workflow backwards.
            target = record.status

        supplied = demographics.model_dump(mode="json")
        state["known_information"] = {
            **state.get("known_information", {}),
            "demographics": supplied,
        }
        state["demographics_review"] = self._codec.demographic_changes(prior, supplied)
        self._store.write(
            record,
            expected_version=expected_version,
            target=target,
            state=state,
            patient_id=patient.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.INTAKE_DEMOGRAPHICS_COLLECTED.value,
            entity_type="patient_intake_session",
            entity_id=record.id,
            metadata={"patient_id": str(patient.id), "origin": origin},
        )
        return self._codec.view(record)
