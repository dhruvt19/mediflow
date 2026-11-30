"""Returning-patient history retrieval (Phase 11A capability 5).

Read-only, patient-scoped retrieval of documented history for an identified
existing patient. Authorization is enforced first and in one place: an admin
may read any patient's history, a doctor only a patient with whom they have a
documented care relationship (an assigned encounter, or a non-cancelled
appointment). The frontend-supplied patient id is never trusted on its own.

Nothing here interprets clinical meaning. Facts are carried with their
provenance and their recording date - ``HistoricalFact`` - so a consumer can
see where each one came from and how much weight to give it. A fact whose date
the source does not record keeps ``recorded_at = None`` and is reported as
``UNKNOWN``; no date is ever invented to make it rankable.

Contact details are excluded from the result (see
``PatientDemographicsSummary``), matching the Phase 4 retrieval policy.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import cast

from sqlalchemy.orm import Session

from app.core.exceptions import PatientNotFoundError
from app.models.enums import ClinicalDocumentStatus
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.clinical_document_repository import ClinicalDocumentRepository
from app.repositories.encounter_repository import EncounterRepository
from app.repositories.intake_record_repository import IntakeRecordRepository
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient import Sex
from app.schemas.patient_intake import (
    HistoricalFact,
    HistoricalFactSourceKind,
    HistoricalFactStatus,
    HistoryDocument,
    PatientDemographicsSummary,
    PatientHistory,
    PatientHistoryItem,
)
from app.services.patient_access import PatientAccessService
from app.services.pre_visit_analysis import (
    SEMANTIC_GROUPS,
    HistoricalFactNormalizer,
)

#: Intake keys that carry medication, allergy, investigation and diagnosis
#: information. Only these are lifted into the fact groups; everything else
#: stays in ``intake_fields`` verbatim. The grouping itself is shared with
#: conflict detection (``app.services.pre_visit_analysis``) so a field can
#: never be one concept here and another there.
_FIELD_GROUPS: tuple[tuple[str, frozenset[str]], ...] = tuple(SEMANTIC_GROUPS.items())

#: Default and maximum number of prior encounters returned.
DEFAULT_ENCOUNTER_LIMIT = 20
MAX_ENCOUNTER_LIMIT = 50

#: Maximum number of finalized documents returned per encounter.
DOCUMENT_LIMIT_PER_ENCOUNTER = 5


class PatientHistoryService:
    """Retrieve authorized, patient-scoped documented history."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._patients = PatientRepository(session)
        self._encounters = EncounterRepository(session)
        self._access = PatientAccessService(session)
        self._appointments = AppointmentRepository(session)
        self._intakes = IntakeRecordRepository(session)
        self._documents = ClinicalDocumentRepository(session)

    def get_history(
        self,
        patient_id: uuid.UUID,
        *,
        current_user: User,
        encounter_limit: int = DEFAULT_ENCOUNTER_LIMIT,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> PatientHistory:
        """Return bounded, provenance-bearing history for one patient.

        ``encounter_limit`` is clamped to :data:`MAX_ENCOUNTER_LIMIT`; the bound
        actually used is reported back on the result, and ``encounters_truncated``
        says whether more matched than were returned. Truncation is never
        silent.
        """

        patient = self._patients.get_by_id(patient_id)
        if patient is None:
            raise PatientNotFoundError()
        if not self._access.may_read(patient_id, current_user=current_user):
            # Same error as "does not exist": never confirm that an
            # unauthorized id names a real patient.
            raise PatientNotFoundError()

        limit = min(max(encounter_limit, 1), MAX_ENCOUNTER_LIMIT)
        # Fetch one more than the bound purely to detect truncation.
        encounters = self._encounters.list_for_patient(
            patient_id=patient_id,
            doctor_id=None,
            status=None,
            created_from=created_from,
            created_to=created_to,
            limit=limit + 1,
        )
        encounters_truncated = len(encounters) > limit
        encounters = encounters[:limit]

        items: list[PatientHistoryItem] = []
        raw_facts: list[HistoricalFact] = []
        # Two queries for the whole history instead of four per encounter (AUD-044).
        encounter_ids = [encounter.id for encounter in encounters]
        latest_intakes = self._intakes.latest_for_encounters(encounter_ids)
        recent_documents = self._documents.recent_for_encounters(
            encounter_ids, per_encounter=DOCUMENT_LIMIT_PER_ENCOUNTER
        )

        for encounter in encounters:
            latest_intake = latest_intakes.get(encounter.id)
            fields = dict(latest_intake.structured_fields) if latest_intake is not None else {}
            if latest_intake is not None:
                for _group, keys in _FIELD_GROUPS:
                    for key in keys:
                        if key in fields:
                            raw_facts.append(
                                HistoricalFact(
                                    value=str(fields[key]),
                                    field=key,
                                    recorded_at=latest_intake.created_at,
                                    encounter_id=encounter.id,
                                    intake_id=latest_intake.id,
                                    document_id=None,
                                    source_kind=HistoricalFactSourceKind.PATIENT_REPORTED,
                                    status=HistoricalFactStatus.UNKNOWN,
                                )
                            )

            documents, document_total = recent_documents.get(encounter.id, ([], 0))
            finalized = [
                document
                for document in documents
                if document.status is ClinicalDocumentStatus.FINALIZED and document.content
            ]
            items.append(
                PatientHistoryItem(
                    encounter_id=encounter.id,
                    reason=encounter.reason,
                    created_at=encounter.created_at,
                    intake_id=latest_intake.id if latest_intake is not None else None,
                    intake_fields=fields,
                    documents=tuple(
                        HistoryDocument(
                            document_id=document.id,
                            content=document.content,
                            created_at=document.created_at,
                        )
                        for document in finalized
                    ),
                    documents_truncated=document_total > DOCUMENT_LIMIT_PER_ENCOUNTER,
                )
            )

        grouped = HistoricalFactNormalizer().normalize(raw_facts)

        return PatientHistory(
            patient_id=patient.id,
            demographics=PatientDemographicsSummary(
                first_name=patient.first_name,
                last_name=patient.last_name,
                date_of_birth=patient.date_of_birth,
                # Validated against ``Sex`` by the summary model itself.
                sex=cast(Sex, patient.sex),
            ),
            prior_encounters=tuple(items),
            medications=grouped.get("medications", ()),
            allergies=grouped.get("allergies", ()),
            investigations=grouped.get("investigations", ()),
            documented_diagnoses=grouped.get("documented_diagnoses", ()),
            has_history=bool(items),
            encounter_limit=limit,
            document_limit_per_encounter=DOCUMENT_LIMIT_PER_ENCOUNTER,
            encounters_truncated=encounters_truncated,
            created_from=created_from,
            created_to=created_to,
            retrieved_at=datetime.now(UTC),
        )
