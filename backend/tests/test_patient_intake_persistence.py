"""Phase 11A hardening regression: persistence across independent sessions.

P0-1: ``POST /symptoms``, ``POST /next-question`` and ``POST /answers`` used to
bypass ``IdempotencyService.run`` and therefore never committed - ``get_db()``
only calls ``Session.close()``, which rolls back. The standard ``client``
fixture hides this because it overrides ``get_db`` to yield one long-lived
shared session for every request in a test.

These tests deliberately use a ``get_db`` override that opens a **brand new
session per request** (the real production shape) and then verify the result
with yet another independent session. That is the only way to prove the writes
are actually committed.

They really COMMIT, so each test uses a unique identity and asserts only on
its own session.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.main import app
from app.models.patient_intake_session import PatientIntakeSession
from app.models.user import User
from tests.committed_cleanup import (
    committed_state,  # noqa: F401  (pytest fixture, used by name)
    shared_admin,
)
from tests.conftest import TestingSessionLocal, auth_header
from tests.helpers import unique_str

BASE = "/api/v1/patient-intake"

# These tests really commit, so every one of them restores the shared
# database afterwards.
pytestmark = pytest.mark.usefixtures("committed_state")


@pytest.fixture
def independent_client() -> Generator[TestClient, None, None]:
    """A TestClient whose ``get_db`` opens a new session per request.

    This mirrors production ``get_db`` exactly: the session is closed at the
    end of the request and never committed by the dependency - the commit is
    owned by ``IdempotencyService.run``. If a mutation does not go through that
    boundary, its writes are discarded here just as they would be in
    production.
    """

    def _override_get_db() -> Generator[Session, None, None]:
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def independent_admin() -> User:
    """The shared committed admin.

    A per-test user cannot be cleaned up afterwards (``audit_events`` is
    append-only and references ``users``), so every real-committing test shares
    this one.
    """

    return shared_admin()


class _Interview:
    """A uniquely-identified interview scaffold for one test."""

    def __init__(self) -> None:
        self.last_name = unique_str("Doe")
        # Digit-only and unique per test: committed rows survive for the whole
        # test session, so a shared phone would make later identities look
        # ambiguous to the matcher.
        self.phone = f"+1-555-{uuid.uuid4().int % 10**8:08d}"
        self.session_id = ""

    @property
    def identity(self) -> dict:
        return {
            "identity": {
                "first_name": "Jane",
                "last_name": self.last_name,
                "date_of_birth": "1990-01-01",
                "phone_number": self.phone,
            }
        }

    @property
    def demographics(self) -> dict:
        return {
            "first_name": "Jane",
            "last_name": self.last_name,
            "date_of_birth": "1990-01-01",
            "sex": "female",
            "phone_number": self.phone,
            "email": None,
            "address": None,
        }

    @property
    def symptoms(self) -> dict:
        return {
            "chief_concern": "Headache for three days",
            "symptoms": [
                {
                    "name": "headache",
                    "description": "I've had a headache for three days.",
                    "onset": "three days ago",
                    "duration": "3 days",
                    "severity": None,
                    "patient_stated_associated_symptoms": [],
                    "patient_stated_concerns": [],
                }
            ],
        }


def _open(client: TestClient, headers: dict) -> _Interview:
    interview = _Interview()
    response = client.post(
        f"{BASE}", json={**interview.identity, "reason_for_visit": "Headache"}, headers=headers
    )
    assert response.status_code == 201, response.text
    interview.session_id = response.json()["state"]["session_id"]
    return interview


def _to_questioning(client: TestClient, headers: dict) -> _Interview:
    interview = _open(client, headers)
    step = client.post(
        f"{BASE}/{interview.session_id}/demographics", json=interview.demographics, headers=headers
    )
    assert step.status_code == 200, step.text
    step = client.post(
        f"{BASE}/{interview.session_id}/symptoms", json=interview.symptoms, headers=headers
    )
    assert step.status_code == 200, step.text
    return interview


def _answer_all(client: TestClient, headers: dict, session_id: str) -> dict:
    for _ in range(16):
        view = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
        question = view["state"]["current_question"]
        if question is None:
            return view
        response = client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": question["question_id"], "answer_text": "No."}},
            headers=headers,
        )
        assert response.status_code == 200, response.text
    raise AssertionError("progressive questioning did not terminate")


def _load_state(session_id: str) -> PatientIntakeSession | None:
    """Read the session from a completely independent connection."""

    verify = TestingSessionLocal()
    try:
        return verify.execute(
            select(PatientIntakeSession).where(PatientIntakeSession.id == session_id)  # type: ignore[arg-type]
        ).scalar_one_or_none()
    finally:
        verify.close()


def test_symptoms_persist_across_independent_sessions(
    independent_client: TestClient, independent_admin: User
) -> None:
    headers = auth_header(independent_admin)
    interview = _to_questioning(independent_client, headers)

    persisted = _load_state(interview.session_id)
    assert persisted is not None, "the intake session must be committed"
    assert persisted.state["known_information"]["symptom_intake"]["chief_concern"] == (
        "Headache for three days"
    )
    assert persisted.status.value == "questioning"


def test_question_state_persists_across_independent_sessions(
    independent_client: TestClient, independent_admin: User
) -> None:
    headers = auth_header(independent_admin)
    interview = _to_questioning(independent_client, headers)

    response = independent_client.post(
        f"{BASE}/{interview.session_id}/next-question", headers=headers
    )
    assert response.status_code == 200, response.text
    question_id = response.json()["state"]["current_question"]["question_id"]

    persisted = _load_state(interview.session_id)
    assert persisted is not None
    assert persisted.state["current_question"]["question_id"] == question_id
    assert [item["question_id"] for item in persisted.state["questions_asked"]] == [question_id]


def test_answers_persist_across_independent_sessions(
    independent_client: TestClient, independent_admin: User
) -> None:
    headers = auth_header(independent_admin)
    interview = _to_questioning(independent_client, headers)

    question = independent_client.post(
        f"{BASE}/{interview.session_id}/next-question", headers=headers
    ).json()["state"]["current_question"]
    response = independent_client.post(
        f"{BASE}/{interview.session_id}/answers",
        json={"answer": {"question_id": question["question_id"], "answer_text": "Three days ago."}},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    persisted = _load_state(interview.session_id)
    assert persisted is not None
    assert persisted.state["answers"] == [
        {"question_id": question["question_id"], "answer_text": "Three days ago."}
    ]
    assert persisted.state["known_information"][question["targets_field"]] == "Three days ago."


def test_full_interview_progresses_in_independent_sessions(
    independent_client: TestClient, independent_admin: User
) -> None:
    """The whole workflow, one brand-new session per request."""

    headers = auth_header(independent_admin)
    interview = _to_questioning(independent_client, headers)

    final = _answer_all(independent_client, headers, interview.session_id)
    assert final["status"] == "ready_for_review"

    completed = independent_client.post(f"{BASE}/{interview.session_id}/complete", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    persisted = _load_state(interview.session_id)
    assert persisted is not None
    assert persisted.status.value == "completed"
    assert persisted.patient_id is not None
    assert persisted.state["completion_status"] == "completed"


def test_completed_intake_is_idempotent_on_retry(
    independent_client: TestClient, independent_admin: User
) -> None:
    headers = auth_header(independent_admin)
    interview = _to_questioning(independent_client, headers)
    _answer_all(independent_client, headers, interview.session_id)

    first = independent_client.post(f"{BASE}/{interview.session_id}/complete", headers=headers)
    second = independent_client.post(f"{BASE}/{interview.session_id}/complete", headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["status"] == "completed"
