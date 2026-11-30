"""Cleanup for tests that really COMMIT.

``raw_session_factory``/``TestingSessionLocal`` produce real, durable writes and
its contract puts the burden of cleanup on the caller. Without it, committed
rows leak into later tests that assert on totals (``test_user_directory``
paginates the user list) or on matcher results (``test_patient_matching`` sees
extra candidates and reports ``AMBIGUOUS``).

``audit_events`` is **append-only** - the database refuses UPDATE and DELETE by
trigger - and ``audit_events.actor_id`` references ``users.id``, so a test user
created for a real-committing test can never be removed. The remedy is to share
a single committed admin (``committed_admin``) and to clean up everything else
(``committed_state``).
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import delete, select

from app.models.enums import UserRole
from app.models.user import User
from tests.conftest import TestingSessionLocal

#: Deleted in this order to satisfy foreign keys. ``audit_events`` and
#: ``users`` are deliberately absent: the audit trail is append-only and users
#: are referenced from it.
_TABLES = (
    "patient_intake_sessions",
    "idempotency_keys",
    "intake_records",
    "clinical_documents",
    "payments",
    "invoice_lines",
    "invoices",
    "medication_records",
    "patient_files",
    "counselling_sessions",
    "appointments",
    "encounters",
    "patients",
)

_SHARED_ADMIN: dict[str, object] = {}


def _model(table_name: str):
    from app.models.appointment import Appointment
    from app.models.clinical_document import ClinicalDocument
    from app.models.counselling_session import CounsellingSession
    from app.models.encounter import Encounter
    from app.models.idempotency_key import IdempotencyKey
    from app.models.intake_record import IntakeRecord
    from app.models.invoice import Invoice, InvoiceLine
    from app.models.medication_record import MedicationRecord
    from app.models.patient import Patient
    from app.models.patient_file import PatientFile
    from app.models.patient_intake_session import PatientIntakeSession
    from app.models.payment import Payment

    return {
        "patient_intake_sessions": PatientIntakeSession,
        "idempotency_keys": IdempotencyKey,
        "intake_records": IntakeRecord,
        "clinical_documents": ClinicalDocument,
        "payments": Payment,
        "invoice_lines": InvoiceLine,
        "invoices": Invoice,
        "medication_records": MedicationRecord,
        "patient_files": PatientFile,
        "counselling_sessions": CounsellingSession,
        "appointments": Appointment,
        "encounters": Encounter,
        "patients": Patient,
    }[table_name]


def _snapshot() -> dict[str, set]:
    seen: dict[str, set] = {}
    session = TestingSessionLocal()
    try:
        for table_name in _TABLES:
            model = _model(table_name)
            seen[table_name] = set(session.execute(select(model.id)).scalars().all())
    finally:
        session.close()
    return seen


def _restore(before: dict[str, set]) -> None:
    session = TestingSessionLocal()
    try:
        for table_name in _TABLES:
            model = _model(table_name)
            current = set(session.execute(select(model.id)).scalars().all())
            added = current - before[table_name]
            if added:
                session.execute(delete(model).where(model.id.in_(added)))
        session.commit()
    finally:
        session.close()


@pytest.fixture
def committed_state() -> Generator[None, None, None]:
    """Leave the shared database unchanged around a real-committing test."""

    before = _snapshot()
    try:
        yield
    finally:
        _restore(before)


def shared_admin() -> User:
    """One committed admin shared by every real-committing test.

    Creating a user per test would leave one undeletable row each (see module
    docstring) and eventually push real users off the paginated user directory.
    """

    if "user" not in _SHARED_ADMIN:
        session = TestingSessionLocal()
        try:
            from tests.raw_factories import make_user

            _SHARED_ADMIN["user"] = make_user(session, role=UserRole.ADMIN)
        finally:
            session.close()
    return _SHARED_ADMIN["user"]  # type: ignore[return-value]


def shared_doctor() -> User:
    """One committed doctor shared by every real-committing test (AUD-015).

    Clinical proposal decisions require a clinician; like ``shared_admin`` this
    is created once so no undeletable per-test user rows accumulate.
    """

    if "doctor" not in _SHARED_ADMIN:
        session = TestingSessionLocal()
        try:
            from tests.raw_factories import make_user

            _SHARED_ADMIN["doctor"] = make_user(session, role=UserRole.DOCTOR)
        finally:
            session.close()
    return _SHARED_ADMIN["doctor"]  # type: ignore[return-value]
