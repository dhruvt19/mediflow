"""Phase 11A hardening regression: identity normalization (P1-12).

The SQL candidate lookup and the Python comparison must use exactly one
policy. Before this module existed the SQL phone expression stripped only
``-``, `` `` and ``.`` while Python stripped every non-digit, so a stored
``+1-555-0100`` could not be found by a probe of the same number.

These tests assert the two implementations agree over a representative input
matrix, and that equivalent phone representations resolve to one patient.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.identity_normalization import (
    SQL_EMAIL,
    SQL_LAST_NAME,
    SQL_NON_DIGIT_PATTERN,
    SQL_PHONE,
    SQL_WHITESPACE_PATTERN,
    canonical_email,
    canonical_identity_key,
    canonical_last_name,
    canonical_phone,
)
from app.models.patient import Patient
from app.schemas.patient_intake import PatientIdentity, PatientMatchStatus
from app.services.patient_matching_service import PatientMatchingService

#: Equivalent spellings of one phone number. The point of the shared policy is
#: that all of these denote the same person.
_PHONE_MATRIX = [
    "+1-555-555-0100",
    "+1 (555) 555-0100",
    "1-555-555-0100",
    "15555550100",
    "+1.555.555.0100",
    "  +1 555 555 0100  ",
]

_NAME_MATRIX = ["Doe", " doe ", "Doe  Smith", "doe\nsmith", "DOE"]


def _sql_scalar(session: Session, expression: str) -> str:
    return str(session.execute(text(f"SELECT {expression}")).scalar_one())


def test_python_and_sql_phone_normalization_agree(db_session: Session) -> None:
    for raw in _PHONE_MATRIX:
        expression = SQL_PHONE.format(column=f"'{raw}'")
        assert _sql_scalar(db_session, expression) == canonical_phone(
            raw
        ), f"phone normalization diverged for {raw!r}"


def test_python_and_sql_email_normalization_agree(db_session: Session) -> None:
    for raw in ["A@Example.com", " a@example.com ", "A@EXAMPLE.COM"]:
        expression = SQL_EMAIL.format(column=f"'{raw}'")
        assert _sql_scalar(db_session, expression) == canonical_email(
            raw
        ), f"email normalization diverged for {raw!r}"


def test_python_and_sql_last_name_normalization_agree(db_session: Session) -> None:
    for raw in _NAME_MATRIX:
        expression = SQL_LAST_NAME.format(column=f"'{raw}'")
        assert _sql_scalar(db_session, expression) == canonical_last_name(
            raw
        ), f"name normalization diverged for {raw!r}"


def test_whitespace_pattern_is_the_one_both_sides_use() -> None:
    assert SQL_WHITESPACE_PATTERN == r"\s+"
    assert SQL_NON_DIGIT_PATTERN == r"\D"


def test_equivalent_phone_representations_find_the_same_patient(
    db_session: Session, admin_user
) -> None:
    """A probe formatted differently from the stored value must still match.

    This is the concrete P1-12 regression: ``+`` used to be stripped in Python
    but not in SQL, so the candidate query missed the row entirely and the
    matcher reported ``NEW``.
    """

    patient = Patient(
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        sex="female",
        phone_number="+1-555-555-0100",
        email=None,
        address=None,
        created_by_id=admin_user.id,
    )
    db_session.add(patient)
    db_session.flush()

    matcher = PatientMatchingService(db_session)
    for probe in _PHONE_MATRIX:
        result = matcher.identify(
            PatientIdentity(
                first_name=None,
                last_name=None,
                date_of_birth=None,
                phone_number=probe,
                email=None,
            )
        )
        assert (
            result.status is not PatientMatchStatus.NEW
        ), f"probe {probe!r} must not report NEW while the patient exists"
        assert result.candidates, f"probe {probe!r} must surface the patient"


def test_conflicting_phone_values_are_reported_as_mismatched(
    db_session: Session, admin_user
) -> None:
    patient = Patient(
        first_name="Jane",
        last_name="Doe",
        date_of_birth=date(1990, 1, 1),
        sex="female",
        phone_number="+1-555-555-0100",
        email=None,
        address=None,
        created_by_id=admin_user.id,
    )
    db_session.add(patient)
    db_session.flush()

    result = PatientMatchingService(db_session).identify(
        PatientIdentity(
            first_name="Jane",
            last_name="Doe",
            date_of_birth=date(1990, 1, 1),
            phone_number="+1-555-555-0199",
            email=None,
        )
    )
    assert result.status is not PatientMatchStatus.MATCHED
    assert result.candidates[0].mismatched_identifiers == ("phone_number",)


def test_identity_key_is_stable_across_phone_formatting() -> None:
    """Equivalent phone spellings must produce one key."""

    keys = {
        canonical_identity_key(
            last_name="Doe",
            date_of_birth=date(1990, 1, 1),
            phone_number=probe,
        )
        for probe in _PHONE_MATRIX
    }
    assert len(keys) == 1, f"one identity must produce one key, got {keys}"


def test_identity_key_ignores_email_entirely() -> None:
    """The lock key is the duplicate-identity tuple: name + DOB + phone.

    Email must not participate, or the same person registered under two
    spellings of their address would compute two keys and escape the
    serialization entirely. The contract is enforced by the signature: there
    is no ``email`` parameter to pass.
    """

    import inspect

    parameters = inspect.signature(canonical_identity_key).parameters
    assert "email" not in parameters
    assert set(parameters) == {"last_name", "date_of_birth", "phone_number"}

    assert canonical_identity_key(
        last_name="Doe", date_of_birth=date(1990, 1, 1), phone_number="15555550100"
    ) == canonical_identity_key(
        last_name="Doe", date_of_birth=date(1990, 1, 1), phone_number="+1-555-555-0100"
    )


def test_identity_key_differs_for_different_people() -> None:
    first = canonical_identity_key(
        last_name="Doe", date_of_birth=date(1990, 1, 1), phone_number="15555550100"
    )
    second = canonical_identity_key(
        last_name="Roe", date_of_birth=date(1990, 1, 1), phone_number="15555550100"
    )
    assert first != second


def test_equivalent_email_spellings_compare_equal() -> None:
    assert canonical_email("A@Example.com") == canonical_email(" a@example.com ")
    assert canonical_email("A@EXAMPLE.COM") == canonical_email("a@example.com")


def test_missing_email_is_distinct_from_present_email() -> None:
    assert canonical_email(None) == ""
    assert canonical_email(None) != canonical_email("a@example.com")
