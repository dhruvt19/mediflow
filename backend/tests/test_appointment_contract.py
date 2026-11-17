"""Appointment HTTP contract: stored replay and explicit transaction recovery."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.exceptions import AppointmentOverlapError, TransactionRetryableError
from app.dependencies.db import get_db
from app.main import app
from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, UserRole
from app.models.idempotency_key import IdempotencyKey
from app.models.patient import Patient
from app.models.user import User
from app.repositories.appointment_repository import AppointmentRepository
from app.schemas.common import ErrorResponse
from app.services.audit_service import AuditService
from tests.committed_cleanup import shared_admin
from tests.conftest import auth_header
from tests.raw_factories import make_patient, make_user

_ENDPOINT = "POST /api/v1/appointments"


@dataclass
class _BookingCase:
    client: TestClient
    payload: dict
    headers: dict[str, str]
    key: str
    doctor_id: uuid.UUID
    session_factory: Callable[[], Session]
    request_sessions: list[Session]


@pytest.fixture
def booking_case(raw_session_factory) -> Generator[_BookingCase, None, None]:
    """Real commits and a new session per HTTP request; clean only owned rows.

    The existing shared admin owns append-only audit rows, avoiding an
    undeletable user per test. Audit events are never updated or deleted.
    """
    admin = shared_admin()
    with raw_session_factory() as setup:
        doctor = make_user(setup, role=UserRole.DOCTOR)
        patient = make_patient(setup, created_by_id=admin.id)
        doctor_id, patient_id = doctor.id, patient.id
    start = datetime(2035, 1, 1, 9, tzinfo=UTC)
    key = str(uuid.uuid4())
    request_sessions: list[Session] = []

    def _request_db() -> Generator[Session, None, None]:
        with raw_session_factory() as session:
            request_sessions.append(session)
            yield session

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _request_db
    try:
        with TestClient(app) as client:
            yield _BookingCase(
                client=client,
                payload={
                    "patient_id": str(patient_id),
                    "doctor_id": str(doctor_id),
                    "scheduled_start": start.isoformat(),
                    "scheduled_end": (start + timedelta(minutes=30)).isoformat(),
                    "reason": "Synthetic appointment contract check",
                },
                headers={**auth_header(admin), "X-Correlation-ID": str(uuid.uuid4())},
                key=key,
                doctor_id=doctor_id,
                session_factory=raw_session_factory,
                request_sessions=request_sessions,
            )
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        with raw_session_factory() as cleanup:
            cleanup.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.endpoint == _ENDPOINT,
                    IdempotencyKey.idempotency_key.in_((key, key + "-winner")),
                )
            )
            cleanup.execute(delete(Appointment).where(Appointment.doctor_id == doctor_id))
            cleanup.execute(delete(Patient).where(Patient.id == patient_id))
            cleanup.execute(delete(User).where(User.id == doctor_id))
            cleanup.commit()


def _assert_counts(case: _BookingCase, *, appointments: int, audits: int, keys: int) -> None:
    with case.session_factory() as verify:
        assert (
            verify.scalar(
                select(func.count())
                .select_from(Appointment)
                .where(Appointment.doctor_id == case.doctor_id)
            )
            == appointments
        )
        assert (
            verify.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.action == AuditAction.APPOINTMENT_CREATED.value,
                    AuditEvent.event_metadata["doctor_id"].astext == str(case.doctor_id),
                )
            )
            == audits
        )
        assert (
            verify.scalar(
                select(func.count())
                .select_from(IdempotencyKey)
                .where(
                    IdempotencyKey.endpoint == _ENDPOINT,
                    IdempotencyKey.idempotency_key.in_((case.key, case.key + "-winner")),
                )
            )
            == keys
        )


def _assert_error(
    response: httpx.Response,
    case: _BookingCase,
    error: AppointmentOverlapError | TransactionRetryableError,
) -> None:
    assert response.status_code == error.status_code
    # Exact envelope and public message exclude SQL, diagnostics, payloads,
    # constraint names and stack traces even when the chained cause has them.
    expected = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        correlation_id=case.headers["X-Correlation-ID"],
    )
    assert response.json() == expected.model_dump()
    assert response.headers["X-Correlation-ID"] == expected.correlation_id


def test_appointment_same_key_same_payload_replays_stored_success(
    booking_case: _BookingCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = booking_case
    headers = {**case.headers, "Idempotency-Key": case.key}
    first = case.client.post("/api/v1/appointments", json=case.payload, headers=headers)
    assert first.status_code == 201

    def _must_not_create_again(*args, **kwargs):
        pytest.fail("stored success replay must not execute the appointment mutation")

    monkeypatch.setattr(AppointmentRepository, "create", _must_not_create_again)
    replay = case.client.post("/api/v1/appointments", json=case.payload, headers=headers)
    assert replay.status_code == 201
    assert replay.json() == first.json()
    _assert_counts(case, appointments=1, audits=1, keys=1)
    with case.session_factory() as verify:
        stored = verify.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.endpoint == _ENDPOINT,
                IdempotencyKey.idempotency_key == case.key,
            )
        )
        assert stored.response_status_code == 201
        assert stored.response_body == first.json()


def test_appointment_same_key_changed_payload_is_rejected(booking_case: _BookingCase) -> None:
    case = booking_case
    headers = {**case.headers, "Idempotency-Key": case.key}
    first = case.client.post("/api/v1/appointments", json=case.payload, headers=headers)
    assert first.status_code == 201
    changed = {**case.payload, "reason": "Different logical submission"}
    rejected = case.client.post("/api/v1/appointments", json=changed, headers=headers)
    assert rejected.status_code == 409
    assert rejected.json()["error_code"] == "idempotency_key_reused"
    _assert_counts(case, appointments=1, audits=1, keys=1)


def test_appointment_rolled_back_503_recovers_same_key_to_terminal_overlap(
    booking_case: _BookingCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case = booking_case
    headers = {**case.headers, "Idempotency-Key": case.key}
    original_record = AuditService.record
    failed_sessions: list[Session] = []
    failed_appointment_ids: list[uuid.UUID] = []

    def _record_then_abort(self: AuditService, **kwargs) -> None:
        original_record(self, **kwargs)
        if kwargs["action"] != AuditAction.APPOINTMENT_CREATED.value:
            return
        # Fail after the appointment, audit and key placeholder are flushed.
        # A genuine 25P02 then passes through the unchanged service classifier.
        failed_sessions.append(self._session)
        failed_appointment_ids.append(kwargs["entity_id"])
        with pytest.raises(DBAPIError) as poisoned:
            self._session.execute(text("SELECT 1/0"))
        assert getattr(poisoned.value.orig, "sqlstate", None) == "22012"
        self._session.execute(text("SELECT 1"))

    with monkeypatch.context() as patch:
        patch.setattr(AuditService, "record", _record_then_abort)
        failed = case.client.post("/api/v1/appointments", json=case.payload, headers=headers)
    _assert_error(failed, case, TransactionRetryableError())
    assert len(failed_sessions) == 1, "no automatic server retry"
    assert not failed_sessions[0].in_transaction()
    _assert_counts(case, appointments=0, audits=0, keys=0)

    # The competing booking commits before the caller chooses to recover.
    winner = case.client.post(
        "/api/v1/appointments",
        json=case.payload,
        headers={**case.headers, "Idempotency-Key": case.key + "-winner"},
    )
    assert winner.status_code == 201
    recovered = case.client.post("/api/v1/appointments", json=case.payload, headers=headers)
    _assert_error(recovered, case, AppointmentOverlapError())
    assert len(case.request_sessions) == 3
    assert len({id(session) for session in case.request_sessions}) == 3
    _assert_counts(case, appointments=1, audits=1, keys=1)
    with case.session_factory() as verify:
        assert verify.get(Appointment, failed_appointment_ids[0]) is None
        assert (
            verify.scalar(
                select(AuditEvent.id).where(AuditEvent.entity_id == failed_appointment_ids[0])
            )
            is None
        )
        assert (
            verify.scalar(
                select(IdempotencyKey.id).where(
                    IdempotencyKey.endpoint == _ENDPOINT,
                    IdempotencyKey.idempotency_key == case.key,
                )
            )
            is None
        )


def test_appointment_without_key_repeated_payload_is_overlap(booking_case: _BookingCase) -> None:
    case = booking_case
    first = case.client.post("/api/v1/appointments", json=case.payload, headers=case.headers)
    assert first.status_code == 201
    repeated = case.client.post("/api/v1/appointments", json=case.payload, headers=case.headers)
    _assert_error(repeated, case, AppointmentOverlapError())
    _assert_counts(case, appointments=1, audits=1, keys=0)


def test_appointment_openapi_declares_success_overlap_and_retryable(client: TestClient) -> None:
    document = client.get("/openapi.json").json()
    operation = document["paths"]["/api/v1/appointments"]["post"]
    responses = operation["responses"]
    for code, model in (
        ("201", "AppointmentPublic"),
        ("409", "ErrorResponse"),
        ("503", "ErrorResponse"),
    ):
        assert responses[code]["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{model}"
        }
    assert "appointment_overlap" in responses["409"]["description"]
    description = responses["503"]["description"]
    for phrase in (
        "transaction_retryable",
        "rolled back",
        "same payload",
        "fresh",
        "Idempotency-Key",
        "does not automatically retry",
    ):
        assert phrase in description
    key_header = next(
        parameter for parameter in operation["parameters"] if parameter["name"] == "Idempotency-Key"
    )
    assert key_header["in"] == "header"
    assert key_header["required"] is False
