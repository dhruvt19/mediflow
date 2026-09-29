"""Phase 11A hardening regression: real concurrent transactions.

P0-3: concurrent registration of the same person must produce one logical
patient, not two rows.

P1-5: intake session mutations must be version-guarded so concurrent requests
cannot overwrite each other's state.

Both use genuinely concurrent transactions on independent connections (the
project's established pattern from ``test_appointments.py``); sequential calls
cannot exercise row locking or optimistic-concurrency conflicts.

These tests really COMMIT, so each one uses a unique identity and the shared
``committed_state`` fixture restores the database afterwards.
"""

from __future__ import annotations

import threading
import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.core.exceptions import ConcurrentModificationError
from app.models.enums import PatientIntakeSessionStatus
from app.models.patient import Patient
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from app.repositories.patient_intake_session_repository import (
    PatientIntakeSessionRepository,
)
from app.schemas.patient_intake import (
    Demographics,
    IntakeAnswer,
    IntakeDecline,
    IntakeStartRequest,
    PatientIdentity,
    SymptomIntake,
)
from app.services.patient_intake_service import PatientIntakeService
from tests.committed_cleanup import (
    committed_state,  # noqa: F401  (pytest fixture, used by name)
    shared_admin,
)
from tests.helpers import unique_str

pytestmark = pytest.mark.usefixtures("committed_state")


def _unique_phone() -> str:
    """A digit-only phone unique to one test.

    Committed rows survive for the whole test session, so a shared phone would
    make later identities look ambiguous to the matcher.
    """

    return f"+1-555-{uuid.uuid4().int % 10**8:08d}"


def _demographics(*, last_name: str, phone_number: str, email: str | None = None) -> Demographics:
    return Demographics(
        first_name="Jane",
        last_name=last_name,
        date_of_birth=date(1990, 1, 1),
        sex="female",
        phone_number=phone_number,
        email=email,
        address=None,
    )


def _identity(*, last_name: str, phone_number: str) -> PatientIdentity:
    return PatientIdentity(
        first_name="Jane",
        last_name=last_name,
        date_of_birth=date(1990, 1, 1),
        phone_number=phone_number,
    )


def _patients_for(raw_session_factory, last_name: str) -> list[Patient]:
    session = raw_session_factory()
    try:
        return list(
            session.execute(select(Patient).where(Patient.last_name == last_name)).scalars().all()
        )
    finally:
        session.close()


# --- P0-3: concurrent registration ------------------------------------------


def test_concurrent_identical_registrations_create_one_patient(raw_session_factory) -> None:
    """Two genuinely concurrent registrations of the same person.

    The advisory lock on the canonical identity key serializes the
    check-then-act window, so the second request resolves to the patient the
    first one created instead of producing a second row.
    """

    admin = shared_admin()
    last_name = unique_str("Doe")
    phone = _unique_phone()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str) -> None:
        session = raw_session_factory()
        try:
            service = PatientIntakeService(session)
            local_admin = session.get(User, admin.id)
            barrier.wait(timeout=10)
            try:
                patient, origin = service.register_patient(
                    _demographics(last_name=last_name, phone_number=phone),
                    current_user=local_admin,
                )
                session.commit()
                results[name] = (origin, str(patient.id))
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_attempt, args=(name,)) for name in ("first", "second")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(results) == 2, f"both attempts must report: {results}"
    created = [outcome for outcome in results.values() if isinstance(outcome, tuple)]
    assert len(created) == 2, f"neither attempt may fail: {results}"

    origins = sorted(outcome[0] for outcome in created)
    assert origins == ["created", "reused"], f"expected one created and one reused: {results}"
    assert (
        len({outcome[1] for outcome in created}) == 1
    ), f"both attempts must resolve to one patient: {results}"
    assert len(_patients_for(raw_session_factory, last_name)) == 1


def test_sequential_registration_reuses_the_existing_patient(raw_session_factory) -> None:
    admin = shared_admin()
    last_name = unique_str("Doe")
    phone = _unique_phone()

    first_session = raw_session_factory()
    first_service = PatientIntakeService(first_session)
    first, first_origin = first_service.register_patient(
        _demographics(last_name=last_name, phone_number=phone),
        current_user=first_session.get(User, admin.id),
    )
    first_session.commit()
    first_session.close()

    second_session = raw_session_factory()
    second_service = PatientIntakeService(second_session)
    second, second_origin = second_service.register_patient(
        _demographics(last_name=last_name, phone_number=phone),
        current_user=second_session.get(User, admin.id),
    )
    second_session.commit()
    second_session.close()

    assert first_origin == "created"
    assert second_origin == "reused"
    assert first.id == second.id
    assert len(_patients_for(raw_session_factory, last_name)) == 1


# --- P1-5: optimistic concurrency ------------------------------------------


def _open_questioning_session(raw_session_factory, admin: User) -> str:
    last_name = unique_str("Roe")
    phone = _unique_phone()
    session = raw_session_factory()
    service = PatientIntakeService(session)
    local_admin = session.get(User, admin.id)

    view = service.start_session(
        IntakeStartRequest(
            identity=_identity(last_name=last_name, phone_number=phone),
            reason_for_visit="Headache",
            demographics=_demographics(last_name=last_name, phone_number=phone),
        ),
        current_user=local_admin,
    )
    service.record_symptoms(
        view.state.session_id,
        SymptomIntake(chief_concern="Headache", symptoms=()),
        current_user=local_admin,
    )
    service.next_question(view.state.session_id, current_user=local_admin)
    session.commit()
    session_id = str(view.state.session_id)
    session.close()
    return session_id


def test_concurrent_answer_submission_cannot_overwrite_state(raw_session_factory) -> None:
    admin = shared_admin()
    session_id = _open_questioning_session(raw_session_factory, admin)

    read = raw_session_factory()
    record = read.get(PatientIntakeSession, uuid.UUID(session_id))
    assert record is not None
    question_id = record.state["current_question"]["question_id"]
    read.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _submit(name: str) -> None:
        session = raw_session_factory()
        try:
            service = PatientIntakeService(session)
            local_admin = session.get(User, admin.id)
            barrier.wait(timeout=10)
            try:
                service.submit_answer(
                    uuid.UUID(session_id),
                    IntakeAnswer(question_id=question_id, answer_text=f"answer from {name}"),
                    current_user=local_admin,
                )
                session.commit()
                results[name] = "ok"
            except ConcurrentModificationError as exc:
                session.rollback()
                results[name] = exc
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_submit, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    outcomes = list(results.values())
    winners = [outcome for outcome in outcomes if outcome == "ok"]
    conflicts = [
        outcome for outcome in outcomes if isinstance(outcome, ConcurrentModificationError)
    ]

    assert len(winners) == 1, f"exactly one writer must win: {results}"
    assert len(conflicts) == 1, f"the loser must get an optimistic-lock conflict: {results}"

    verify = raw_session_factory()
    record = verify.get(PatientIntakeSession, uuid.UUID(session_id))
    answers = record.state["answers"]
    verify.close()
    assert len(answers) == 1, "a losing write must never land"


def test_stale_version_update_is_rejected(raw_session_factory) -> None:
    admin = shared_admin()
    session_id = _open_questioning_session(raw_session_factory, admin)

    stale_read = raw_session_factory()
    stale = stale_read.get(PatientIntakeSession, uuid.UUID(session_id))
    stale_version = stale.version
    stale_read.close()

    service_session = raw_session_factory()
    service = PatientIntakeService(service_session)
    local_admin = service_session.get(User, admin.id)
    current = service_session.get(PatientIntakeSession, uuid.UUID(session_id))
    question_id = current.state["current_question"]["question_id"]
    service.decline_question(
        uuid.UUID(session_id),
        IntakeDecline(question_id=question_id, targets_field="symptom_onset", reason="skipped"),
        current_user=local_admin,
    )
    service_session.commit()
    service_session.close()

    verify = raw_session_factory()
    record = verify.get(PatientIntakeSession, uuid.UUID(session_id))
    assert record.version == stale_version + 1

    applied = PatientIntakeSessionRepository(verify).update(
        record, expected_version=stale_version, state=dict(record.state)
    )
    verify.close()
    assert applied is False, "a stale version must never be applied"


def test_version_increments_on_every_mutation(raw_session_factory) -> None:
    admin = shared_admin()
    session_id = _open_questioning_session(raw_session_factory, admin)

    verify = raw_session_factory()
    record = verify.get(PatientIntakeSession, uuid.UUID(session_id))
    assert record.version >= 3, "start + symptoms + next-question must each bump the version"
    assert record.status is PatientIntakeSessionStatus.QUESTIONING
    verify.close()


# --- P0-3/P1-4: registration serialization across email variants ------------


def _race_registrations(
    raw_session_factory,
    admin: User,
    *,
    last_name: str,
    phone: str,
    emails: tuple[str | None, ...],
) -> dict[str, object]:
    barrier = threading.Barrier(len(emails))
    results: dict[str, object] = {}

    def _attempt(name: str, email: str | None) -> None:
        session = raw_session_factory()
        try:
            service = PatientIntakeService(session)
            local_admin = session.get(User, admin.id)
            barrier.wait(timeout=10)
            try:
                patient, origin = service.register_patient(
                    _demographics(last_name=last_name, phone_number=phone, email=email),
                    current_user=local_admin,
                )
                session.commit()
                results[name] = (origin, str(patient.id))
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    threads = [
        threading.Thread(target=_attempt, args=(f"r{index}", email))
        for index, email in enumerate(emails)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    return results


def test_concurrent_registration_with_different_emails_creates_one_patient(
    raw_session_factory,
) -> None:
    """Email must not be part of the serialization key (closure item 4).

    The same person submitted under two different addresses would otherwise
    derive two lock keys and race past the duplicate check.
    """

    admin = shared_admin()
    last_name = unique_str("Doe")
    phone = _unique_phone()

    results = _race_registrations(
        raw_session_factory,
        admin,
        last_name=last_name,
        phone=phone,
        emails=("ann@example.com", "ann.doe@example.com"),
    )

    created = [o for o in results.values() if isinstance(o, tuple)]
    assert len(created) == 2, f"neither attempt may fail: {results}"
    assert sorted(o[0] for o in created) == ["created", "reused"], f"got {results}"
    assert len({o[1] for o in created}) == 1
    assert len(_patients_for(raw_session_factory, last_name)) == 1


def test_concurrent_registration_with_absent_emails_creates_one_patient(
    raw_session_factory,
) -> None:
    admin = shared_admin()
    last_name = unique_str("Doe")
    phone = _unique_phone()

    results = _race_registrations(
        raw_session_factory,
        admin,
        last_name=last_name,
        phone=phone,
        emails=(None, None),
    )

    created = [o for o in results.values() if isinstance(o, tuple)]
    assert len(created) == 2, f"neither attempt may fail: {results}"
    assert sorted(o[0] for o in created) == ["created", "reused"], f"got {results}"
    assert len(_patients_for(raw_session_factory, last_name)) == 1


def test_registration_through_both_endpoints_creates_one_patient(raw_session_factory) -> None:
    """Closure item 3: the admin patients API is guarded too.

    One thread registers through the intake workflow, the other through
    ``PatientService.create_patient`` - the two paths that previously could
    each produce a row for the same person.
    """

    from app.core.exceptions import DuplicatePatientError
    from app.schemas.patient import PatientCreate
    from app.services.patient_service import PatientService

    admin = shared_admin()
    last_name = unique_str("Doe")
    phone = _unique_phone()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _via_intake() -> None:
        session = raw_session_factory()
        try:
            service = PatientIntakeService(session)
            local_admin = session.get(User, admin.id)
            barrier.wait(timeout=10)
            try:
                patient, origin = service.register_patient(
                    _demographics(last_name=last_name, phone_number=phone),
                    current_user=local_admin,
                )
                session.commit()
                results["intake"] = (origin, str(patient.id))
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results["intake"] = exc
        finally:
            session.close()

    def _via_patients_api() -> None:
        session = raw_session_factory()
        try:
            service = PatientService(session)
            local_admin = session.get(User, admin.id)
            barrier.wait(timeout=10)
            try:
                patient = service.create_patient(
                    PatientCreate(
                        first_name="Jane",
                        last_name=last_name,
                        date_of_birth=date(1990, 1, 1),
                        sex="female",
                        phone_number=phone,
                    ),
                    current_user=local_admin,
                )
                session.commit()
                results["api"] = ("created", str(patient.id))
            except DuplicatePatientError as exc:
                session.rollback()
                results["api"] = exc
            except Exception as exc:  # noqa: BLE001 - recorded for the assertion
                session.rollback()
                results["api"] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=_via_intake), threading.Thread(target=_via_patients_api)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert len(results) == 2, f"both attempts must report: {results}"
    rows = _patients_for(raw_session_factory, last_name)
    assert len(rows) == 1, f"exactly one patient row expected, found {len(rows)}: {results}"
