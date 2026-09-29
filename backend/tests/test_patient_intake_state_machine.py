"""Phase 11A hardening regression: state machine, idempotency, skip semantics.

P1-6 ``next-question`` must be idempotent - a retry may not burn a question.
P1-7 skipping must be a recorded decision with a recovery path, never a route
to false completion or a permanent dead end.
P1-11 ``ALLOWED_INTAKE_TRANSITIONS`` must be the single enforced policy.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.enums import PatientIntakeSessionStatus
from app.models.user import User
from app.services.patient_intake_service import (
    ALLOWED_INTAKE_TRANSITIONS,
    transition_allowed,
)
from tests.conftest import auth_header
from tests.test_patient_intake import DEMOGRAPHICS, SYMPTOMS, answer_all, start_session

BASE = "/api/v1/patient-intake"


# --- P1-11: one authoritative transition policy ----------------------------


def test_transition_table_covers_every_state_and_is_terminal_safe() -> None:
    statuses = set(PatientIntakeSessionStatus)
    assert set(ALLOWED_INTAKE_TRANSITIONS) == statuses, "every state must be declared"
    for status in statuses:
        for target in ALLOWED_INTAKE_TRANSITIONS[status]:
            assert target in statuses
    assert ALLOWED_INTAKE_TRANSITIONS[PatientIntakeSessionStatus.COMPLETED] == frozenset()
    assert ALLOWED_INTAKE_TRANSITIONS[PatientIntakeSessionStatus.ABANDONED] == frozenset()


def test_transition_table_rejects_backward_and_skipping_moves() -> None:
    assert not transition_allowed(
        PatientIntakeSessionStatus.QUESTIONING, PatientIntakeSessionStatus.NEEDS_DEMOGRAPHICS
    )
    assert not transition_allowed(
        PatientIntakeSessionStatus.COMPLETED, PatientIntakeSessionStatus.QUESTIONING
    )
    assert not transition_allowed(
        PatientIntakeSessionStatus.READY_FOR_REVIEW, PatientIntakeSessionStatus.NEEDS_SYMPTOMS
    )


def test_symptoms_cannot_be_submitted_before_demographics(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)

    response = client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_intake_state"


def test_complete_rejects_an_incomplete_intake(client: TestClient, admin_user: User) -> None:
    """Incomplete information is never represented as completed information."""

    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    # Ask for one question and skip the rest of the plan without answering.
    for _ in range(8):
        view = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
        question = view["state"]["current_question"]
        if question is None:
            break
        client.post(
            f"{BASE}/{session_id}/decline",
            json={
                "decline": {
                    "question_id": question["question_id"],
                    "targets_field": question["targets_field"],
                    "reason": "skipped",
                }
            },
            headers=headers,
        )

    state = client.get(f"{BASE}/{session_id}", headers=headers).json()
    assert state["status"] != "completed"
    assert state["state"]["missing_information"], "missing fields must stay visible"

    completed = client.post(f"{BASE}/{session_id}/complete", headers=headers)
    assert completed.status_code == 409
    assert completed.json()["error_code"] == "invalid_intake_state"


def test_terminal_state_cannot_be_mutated(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)
    answer_all(client, headers, session_id)
    assert client.post(f"{BASE}/{session_id}/complete", headers=headers).json()["status"] == (
        "completed"
    )

    for path, body in (
        ("symptoms", SYMPTOMS),
        (
            "answers",
            {"answer": {"question_id": "q-1-symptom_onset", "answer_text": "late"}},
        ),
    ):
        response = client.post(f"{BASE}/{session_id}/{path}", json=body, headers=headers)
        assert response.status_code == 409, f"{path} must be rejected after completion"
        assert response.json()["error_code"] == "invalid_intake_state"


def test_abandon_is_explicit_and_terminal(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)

    abandoned = client.post(f"{BASE}/{session_id}/abandon", headers=headers)
    assert abandoned.status_code == 200, abandoned.text
    assert abandoned.json()["status"] == "abandoned"

    response = client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)
    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_intake_state"


# --- P1-6: next-question idempotency ---------------------------------------


def test_repeated_next_question_does_not_skip_a_question(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    first = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
    retry = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
    third = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()

    assert first["state"]["current_question"] is not None
    assert retry["state"]["current_question"] == first["state"]["current_question"]
    assert third["state"]["current_question"] == first["state"]["current_question"]
    assert len(third["state"]["questions_asked"]) == 1, "a retry must not append a question"


def test_same_idempotency_key_replays_the_original_response(
    client: TestClient, admin_user: User
) -> None:
    headers = {
        **auth_header(admin_user),
        "Idempotency-Key": "next-question-replay",
        "Content-Type": "application/json",
    }
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    first = client.post(f"{BASE}/{session_id}/next-question", json={}, headers=headers)
    replay = client.post(f"{BASE}/{session_id}/next-question", json={}, headers=headers)

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert len(replay.json()["state"]["questions_asked"]) == 1


# --- P1-7: skip semantics --------------------------------------------------


def test_skipping_records_the_decision_and_re_offers_required_questions(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    skipped_ids: list[str] = []
    for _ in range(10):
        view = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
        question = view["state"]["current_question"]
        if question is None:
            break
        response = client.post(
            f"{BASE}/{session_id}/decline",
            json={
                "decline": {
                    "question_id": question["question_id"],
                    "targets_field": question["targets_field"],
                    "reason": "unavailable",
                }
            },
            headers=headers,
        )
        assert response.status_code == 200, response.text
        skipped_ids.append(question["question_id"])

    assert skipped_ids, "skipping must still interact with the interview"
    state = client.get(f"{BASE}/{session_id}", headers=headers).json()

    # The decisions are on record, and required fields are still missing.
    recorded = {item["question_id"] for item in state["state"]["skipped_questions"]}
    assert set(skipped_ids) <= recorded
    assert state["state"]["missing_information"], "skipping must not fabricate information"
    assert state["status"] == "questioning", "the interview stays resumable"
    assert state["state"]["completion_status"] != "completed"


def test_skipped_required_question_is_re_offered_as_a_recovery_path(
    client: TestClient, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    first = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
    question = first["state"]["current_question"]
    client.post(
        f"{BASE}/{session_id}/decline",
        json={
            "decline": {
                "question_id": question["question_id"],
                "targets_field": question["targets_field"],
                "reason": "skipped",
            }
        },
        headers=headers,
    )

    # Answer everything else, then the skipped required question must come back.
    for _ in range(10):
        view = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
        current = view["state"]["current_question"]
        if current is None:
            break
        if current["question_id"] == question["question_id"]:
            assert current["targets_field"] == question["targets_field"]
            return
        client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": current["question_id"], "answer_text": "No."}},
            headers=headers,
        )

    raise AssertionError("a skipped required question must be re-offered")


def test_answering_after_skip_reaches_review(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    for _ in range(12):
        view = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()
        question = view["state"]["current_question"]
        if question is None:
            break
        client.post(
            f"{BASE}/{session_id}/answers",
            json={"answer": {"question_id": question["question_id"], "answer_text": "No."}},
            headers=headers,
        )

    final = client.get(f"{BASE}/{session_id}", headers=headers).json()
    assert final["status"] == "ready_for_review"
    assert final["state"]["missing_information"] == []


def test_duplicate_answer_submission_is_a_no_op(client: TestClient, admin_user: User) -> None:
    headers = auth_header(admin_user)
    session_id = start_session(client, headers)
    client.post(f"{BASE}/{session_id}/demographics", json=DEMOGRAPHICS, headers=headers)
    client.post(f"{BASE}/{session_id}/symptoms", json=SYMPTOMS, headers=headers)

    question = client.post(f"{BASE}/{session_id}/next-question", headers=headers).json()["state"][
        "current_question"
    ]
    payload = {"answer": {"question_id": question["question_id"], "answer_text": "Three days."}}

    first = client.post(f"{BASE}/{session_id}/answers", json=payload, headers=headers)
    duplicate = client.post(f"{BASE}/{session_id}/answers", json=payload, headers=headers)

    assert first.status_code == 200
    assert duplicate.status_code == 200
    assert len(duplicate.json()["state"]["answers"]) == 1, "a duplicate must not append twice"
