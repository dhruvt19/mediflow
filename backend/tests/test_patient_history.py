"""Phase 11A capability 5: returning-patient history retrieval and scoping."""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy.orm import Session

from app.core.exceptions import PatientNotFoundError
from app.models.enums import ClinicalDocumentStatus, UserRole
from app.schemas.patient_intake import (
    HistoricalFact,
    HistoricalFactSourceKind,
    HistoricalFactStatus,
)
from app.services.patient_history_service import PatientHistoryService
from tests.raw_factories import (
    make_clinical_document,
    make_encounter,
    make_intake_record,
    make_patient,
    make_user,
)


def test_existing_history_is_returned_with_provenance(
    db_session: Session, admin_user, doctor_user
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    encounter = make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    make_intake_record(db_session, encounter_id=encounter.id, recorded_by_id=doctor_user.id)
    make_clinical_document(
        db_session,
        encounter_id=encounter.id,
        authored_by_id=doctor_user.id,
        status=ClinicalDocumentStatus.FINALIZED,
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert history.has_history is True
    assert history.patient_id == patient.id
    assert len(history.prior_encounters) == 1
    assert history.prior_encounters[0].encounter_id == encounter.id
    assert history.prior_encounters[0].documents
    assert history.demographics.first_name == patient.first_name


def test_no_history_is_explicitly_empty(db_session: Session, admin_user) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert history.has_history is False
    assert history.prior_encounters == ()
    assert history.medications == ()
    assert history.allergies == ()


def test_draft_documents_are_not_surfaced_as_history(
    db_session: Session, admin_user, doctor_user
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    encounter = make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    make_clinical_document(
        db_session,
        encounter_id=encounter.id,
        authored_by_id=doctor_user.id,
        status=ClinicalDocumentStatus.DRAFTED,
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert history.prior_encounters[0].documents == ()


def test_doctor_with_shared_encounter_may_read_history(
    db_session: Session, admin_user, doctor_user
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=doctor_user)

    assert history.patient_id == patient.id


def test_doctor_with_an_appointment_may_read_history(db_session: Session, admin_user) -> None:
    """An appointment is a documented care relationship.

    This is the case the appointment/intake workflow exists for: a doctor
    preparing to see a patient they have not previously seen.
    """

    from app.models.enums import AppointmentStatus
    from tests.raw_factories import make_appointment, make_user

    patient = make_patient(db_session, created_by_id=admin_user.id)
    booked_doctor = make_user(db_session, role=UserRole.DOCTOR)
    make_appointment(
        db_session,
        patient_id=patient.id,
        doctor_id=booked_doctor.id,
        created_by_id=admin_user.id,
        scheduled_start=datetime(2026, 1, 1, 9, 0),
        scheduled_end=datetime(2026, 1, 1, 9, 30),
        status=AppointmentStatus.SCHEDULED,
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=booked_doctor)

    assert history.patient_id == patient.id


def test_unauthorized_doctor_gets_not_found_not_forbidden(db_session: Session, admin_user) -> None:
    """Never confirm that an unauthorized id names a real patient."""

    patient = make_patient(db_session, created_by_id=admin_user.id)
    unrelated_doctor = make_user(db_session, role=UserRole.DOCTOR)

    with pytest.raises(PatientNotFoundError):
        PatientHistoryService(db_session).get_history(patient.id, current_user=unrelated_doctor)


def test_unknown_patient_is_not_found(db_session: Session, admin_user) -> None:
    with pytest.raises(PatientNotFoundError):
        PatientHistoryService(db_session).get_history(uuid.uuid4(), current_user=admin_user)


# --- closure items 5-7: bounds, provenance, demographics policy -------------


def _intake(
    session: Session,
    *,
    encounter_id,
    recorded_by_id,
    fields: dict,
    created_at: datetime | None = None,
):
    from app.models.enums import IntakeValidationStatus
    from app.models.intake_record import IntakeRecord

    record = IntakeRecord(
        encounter_id=encounter_id,
        structured_fields=fields,
        validation_status=IntakeValidationStatus.COMPLETE,
        recorded_by_id=recorded_by_id,
    )
    if created_at is not None:
        record.created_at = created_at
    session.add(record)
    session.flush()
    return record


def test_history_exposes_its_bounds_and_truncation(db_session: Session, admin_user) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert history.encounter_limit > 0
    assert history.document_limit_per_encounter > 0
    assert history.encounters_truncated is False
    assert history.retrieved_at is not None


def test_history_respects_the_encounter_bound(db_session: Session, admin_user, doctor_user):
    patient = make_patient(db_session, created_by_id=admin_user.id)
    for _ in range(3):
        make_encounter(
            db_session,
            patient_id=patient.id,
            assigned_doctor_id=doctor_user.id,
            created_by_id=admin_user.id,
        )

    history = PatientHistoryService(db_session).get_history(
        patient.id, current_user=admin_user, encounter_limit=2
    )

    assert len(history.prior_encounters) == 2
    assert history.encounter_limit == 2
    assert history.encounters_truncated is True, "truncation must never be silent"


def test_history_filters_by_date_range(db_session: Session, admin_user, doctor_user) -> None:
    from datetime import UTC, datetime, timedelta

    patient = make_patient(db_session, created_by_id=admin_user.id)
    make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )

    future = datetime.now(UTC) + timedelta(days=3650)
    history = PatientHistoryService(db_session).get_history(
        patient.id, current_user=admin_user, created_from=future
    )

    assert history.prior_encounters == ()
    assert history.created_from == future
    assert history.has_history is False


def test_facts_carry_provenance_and_recording_date(
    db_session: Session, admin_user, doctor_user
) -> None:
    patient = make_patient(db_session, created_by_id=admin_user.id)
    encounter = make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    intake = _intake(
        db_session,
        encounter_id=encounter.id,
        recorded_by_id=doctor_user.id,
        fields={"medications": "metformin 500 mg", "allergies": "penicillin"},
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert len(history.medications) == 1
    medication = history.medications[0]
    assert medication.value == "metformin 500 mg"
    assert medication.field == "medications"
    assert medication.encounter_id == encounter.id
    assert medication.intake_id == intake.id
    assert medication.document_id is None
    assert medication.source_kind.value == "patient_reported"
    assert medication.recorded_at is not None
    assert medication.status.value == "current"

    assert history.allergies[0].value == "penicillin"
    assert history.allergies[0].status.value == "current"


def test_older_facts_are_superseded_and_never_invented_as_current(
    db_session: Session, admin_user, doctor_user
) -> None:
    from datetime import UTC, datetime

    patient = make_patient(db_session, created_by_id=admin_user.id)
    older = make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    newer = make_encounter(
        db_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor_user.id,
        created_by_id=admin_user.id,
    )
    _intake(
        db_session,
        encounter_id=older.id,
        recorded_by_id=doctor_user.id,
        fields={"medications": "metformin 500 mg"},
        created_at=datetime(2024, 1, 1, tzinfo=UTC),
    )
    _intake(
        db_session,
        encounter_id=newer.id,
        recorded_by_id=doctor_user.id,
        fields={"medications": "metformin 1000 mg"},
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    by_value = {fact.value: fact.status.value for fact in history.medications}
    assert by_value["metformin 1000 mg"] == "current"
    assert by_value["metformin 500 mg"] == "superseded"
    assert all(fact.recorded_at is not None for fact in history.medications)


def test_facts_recorded_at_the_same_instant_are_all_current(
    db_session: Session, admin_user, doctor_user
) -> None:
    """With no finer ordering available, nothing supersedes anything.

    Ranking is never invented to break a tie.
    """

    from datetime import UTC, datetime

    patient = make_patient(db_session, created_by_id=admin_user.id)
    when = datetime(2025, 6, 1, tzinfo=UTC)
    for value in ("metformin 500 mg", "metformin 1000 mg"):
        encounter = make_encounter(
            db_session,
            patient_id=patient.id,
            assigned_doctor_id=doctor_user.id,
            created_by_id=admin_user.id,
        )
        _intake(
            db_session,
            encounter_id=encounter.id,
            recorded_by_id=doctor_user.id,
            fields={"medications": value},
            created_at=when,
        )

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    assert {fact.status.value for fact in history.medications} == {"current"}


def test_undated_facts_are_never_ranked_as_current() -> None:
    """A fact with no recorded date cannot be ranked - and is not assumed current."""

    from app.services.pre_visit_analysis import HistoricalFactNormalizer

    fact = HistoricalFact(
        value="metformin 500 mg",
        field="medications",
        recorded_at=None,
        encounter_id=uuid.uuid4(),
        intake_id=uuid.uuid4(),
        document_id=None,
        source_kind=HistoricalFactSourceKind.PATIENT_REPORTED,
        status=HistoricalFactStatus.UNKNOWN,
    )

    grouped = HistoricalFactNormalizer().normalize([fact])

    ranked = grouped["medications"]
    assert ranked[0].recorded_at is None
    assert ranked[0].status.value == "unknown"


def test_history_never_exposes_contact_details(db_session: Session, admin_user) -> None:
    """Closure item 7: aligns history with the Phase 4 retrieval policy."""

    patient = make_patient(db_session, created_by_id=admin_user.id)

    history = PatientHistoryService(db_session).get_history(patient.id, current_user=admin_user)

    summary = history.demographics
    assert set(summary.model_dump().keys()) == {
        "first_name",
        "last_name",
        "date_of_birth",
        "sex",
    }
    assert "phone_number" not in history.model_dump()["demographics"]
    assert "email" not in history.model_dump()["demographics"]
    assert "address" not in history.model_dump()["demographics"]
