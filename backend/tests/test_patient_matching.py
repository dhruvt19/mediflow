"""Phase 11A capability 1: existing/new/ambiguous patient detection."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.patient import Patient
from app.schemas.patient_intake import PatientIdentity, PatientMatchStatus
from app.services.patient_matching_service import PatientMatchingService

#: Phones unique to this test run. Identity resolution is global, and other
#: suites commit patient rows with fixed phone numbers (e.g.
#: ``tests/test_idempotency.py``); a fixed phone here would make those
#: leftovers look like ambiguous candidates.
_RUN = uuid4().int % 10**8
_PHONE_A = f"+1-555-{_RUN:08d}"
_PHONE_B = f"+1-555-{(_RUN + 1) % 10**8:08d}"
_PHONE_OTHER = f"+1-555-{(_RUN + 2) % 10**8:08d}"
_PHONE_MISSING = f"+1-555-{(_RUN + 3) % 10**8:08d}"


def _make_patient(
    session: Session,
    *,
    created_by_id,
    first_name: str = "Jane",
    last_name: str = "Doe",
    date_of_birth: date = date(1990, 1, 1),
    phone_number: str = _PHONE_A,
    email: str | None = None,
) -> Patient:
    patient = Patient(
        first_name=first_name,
        last_name=last_name,
        date_of_birth=date_of_birth,
        sex="female",
        phone_number=phone_number,
        email=email,
        address=None,
        created_by_id=created_by_id,
    )
    session.add(patient)
    session.flush()
    return patient


def _identity(**overrides: object) -> PatientIdentity:
    base = {
        "first_name": "Jane",
        "last_name": "Doe",
        "date_of_birth": date(1990, 1, 1),
        "phone_number": _PHONE_A,
    }
    base.update(overrides)
    return PatientIdentity(**base)  # type: ignore[arg-type]


def test_exact_existing_match(db_session: Session, admin_user) -> None:
    patient = _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_A,
    )
    result = PatientMatchingService(db_session).identify(_identity())

    assert result.status is PatientMatchStatus.MATCHED
    assert result.candidates[0].patient_id == patient.id
    assert "phone_number" in result.candidates[0].matched_identifiers


def test_no_match_returns_new(db_session: Session) -> None:
    result = PatientMatchingService(db_session).identify(_identity())
    assert result.status is PatientMatchStatus.NEW
    assert result.candidates == ()


def test_ambiguous_match_never_becomes_existing(db_session: Session, admin_user) -> None:
    for phone in (_PHONE_A, _PHONE_B):
        _make_patient(
            db_session,
            created_by_id=admin_user.id,
            first_name="Jane",
            last_name="Doe",
            date_of_birth=date(1990, 1, 1),
            phone_number=phone,
        )
    result = PatientMatchingService(db_session).identify(_identity())

    assert result.status is PatientMatchStatus.AMBIGUOUS
    assert result.status is not PatientMatchStatus.MATCHED
    assert len(result.candidates) == 2


def test_incomplete_identifier_cannot_match(db_session: Session, admin_user) -> None:
    """A name alone is never enough to identify a patient."""

    _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_A,
    )
    result = PatientMatchingService(db_session).identify(
        _identity(phone_number=None, date_of_birth=None, first_name=None, email=None)
    )

    assert result.status is not PatientMatchStatus.MATCHED


def test_conflicting_identifiers_are_ambiguous(db_session: Session, admin_user) -> None:
    """The phone belongs to one patient and the name/DOB to another."""

    _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_A,
    )
    _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Janet",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_OTHER,
    )
    result = PatientMatchingService(db_session).identify(
        _identity(first_name="Janet", phone_number=_PHONE_A)
    )

    assert result.status is PatientMatchStatus.AMBIGUOUS
    assert len(result.candidates) == 2


def test_partial_demographic_match_is_not_a_match(db_session: Session, admin_user) -> None:
    """Name and DOB without a strong identifier never auto-match."""

    _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_A,
    )
    result = PatientMatchingService(db_session).identify(
        _identity(phone_number=_PHONE_MISSING, email=None)
    )

    assert result.status is PatientMatchStatus.AMBIGUOUS
    assert result.candidates[0].mismatched_identifiers == ("phone_number",)


def test_email_normalisation_is_case_insensitive(db_session: Session, admin_user) -> None:
    patient = _make_patient(
        db_session,
        created_by_id=admin_user.id,
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        phone_number=_PHONE_A,
        email="Jane.Doe@Example.COM",
    )
    result = PatientMatchingService(db_session).identify(_identity(email="jane.doe@example.com"))

    assert result.status is PatientMatchStatus.MATCHED
    assert result.candidates[0].patient_id == patient.id


def test_confirmed_duplicate_is_not_hidden_after_25_household_phone_candidates(
    db_session: Session, admin_user
) -> None:
    tag = uuid4().hex
    phone = f"+1-555-{uuid4().int % 10**8:08d}"
    for number in range(30):
        _make_patient(
            db_session,
            created_by_id=admin_user.id,
            last_name=f"A-{tag}-{number:02d}",
            phone_number=phone,
        )
    target = _make_patient(
        db_session, created_by_id=admin_user.id, last_name=f"Z-{tag}", phone_number=phone
    )
    duplicates = PatientMatchingService(db_session).find_confirmed_duplicates(
        _identity(last_name=target.last_name, phone_number=phone)
    )
    assert [patient.id for patient in duplicates] == [target.id]


def test_confirmed_duplicate_probe_remains_ambiguous_for_two_real_matches(
    db_session: Session, admin_user
) -> None:
    surname = f"Z-{uuid4().hex}"
    phone = f"+1-555-{uuid4().int % 10**8:08d}"
    expected = {
        _make_patient(
            db_session, created_by_id=admin_user.id, last_name=surname, phone_number=phone
        ).id
        for _ in range(2)
    }
    found = PatientMatchingService(db_session).find_confirmed_duplicates(
        _identity(last_name=surname, phone_number=phone)
    )
    assert {patient.id for patient in found} == expected
