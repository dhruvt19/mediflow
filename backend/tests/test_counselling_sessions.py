"""Counselling history tests: recording, corrections, the follow-up rule, and
who is allowed to rewrite someone else's account of a conversation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import (
    create_appointment,
    create_counselling_session,
    create_encounter,
    create_patient,
    current_version,
)

# --- create ------------------------------------------------------------------


def test_admin_can_record_a_counselling_session(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    assert body["topic"] == "Metformin administration"
    assert body["category"] == "medication"
    assert body["format"] == "in_person"
    assert body["understanding"] == "understood"
    assert body["duration_minutes"] == 15
    assert body["counsellor_id"] == str(admin_user.id)
    assert body["recorded_by_id"] == str(admin_user.id)
    assert body["follow_up_required"] is False


def test_the_session_date_is_distinct_from_the_creation_time(
    client: TestClient, admin_user: User
) -> None:
    """Sessions are frequently typed up afterwards. The record must carry when
    the conversation happened, not when the row was written."""

    patient = create_patient(client, auth_header(admin_user))
    delivered = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)

    body = create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(admin_user.id),
        session_date=delivered.isoformat(),
    )

    assert body["session_date"].startswith("2026-03-02T09:30:00")
    assert body["session_date"] != body["created_at"]


def test_counsellor_and_recorder_are_separate_fields(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """The person who delivered the session is frequently not the person who
    typed it up."""

    patient = create_patient(client, auth_header(admin_user))

    body = create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(doctor_user.id),
    )

    assert body["counsellor_id"] == str(doctor_user.id)
    assert body["recorded_by_id"] == str(admin_user.id)


def test_a_flagged_follow_up_must_say_what_to_follow_up_on(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/counselling-sessions",
        json={
            "patient_id": patient["id"],
            "topic": "Diet",
            "category": "diet",
            "format": "in_person",
            "session_date": datetime.now(UTC).isoformat(),
            "counsellor_id": str(admin_user.id),
            "summary": "Discussed sodium intake.",
            "understanding": "needs_follow_up",
            "follow_up_required": True,
            "follow_up_notes": "   ",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_counselling_data"


def test_a_flagged_follow_up_with_notes_is_accepted(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    body = create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(admin_user.id),
        follow_up_required=True,
        follow_up_notes="Reinforce fluid restriction at the next visit.",
    )

    assert body["follow_up_required"] is True
    assert body["follow_up_notes"] == "Reinforce fluid restriction at the next visit."


def test_counsellor_must_be_an_active_user(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/counselling-sessions",
        json={
            "patient_id": patient["id"],
            "topic": "Diet",
            "category": "diet",
            "format": "in_person",
            "session_date": datetime.now(UTC).isoformat(),
            "counsellor_id": str(uuid.uuid4()),
            "summary": "Discussed sodium intake.",
            "understanding": "understood",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_user_reference"


def test_encounter_of_another_patient_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    encounter_b = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        assigned_doctor_id=str(doctor_user.id),
    )

    response = client.post(
        "/api/v1/counselling-sessions",
        json={
            "patient_id": patient_a["id"],
            "encounter_id": encounter_b["id"],
            "topic": "Diet",
            "category": "diet",
            "format": "in_person",
            "session_date": datetime.now(UTC).isoformat(),
            "counsellor_id": str(admin_user.id),
            "summary": "Discussed sodium intake.",
            "understanding": "understood",
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_encounter_reference"


# --- listing -----------------------------------------------------------------


def test_list_returns_only_that_patients_sessions(client: TestClient, admin_user: User) -> None:
    patient_a = create_patient(client, auth_header(admin_user))
    patient_b = create_patient(client, auth_header(admin_user))
    create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient_a["id"],
        counsellor_id=str(admin_user.id),
    )
    create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        counsellor_id=str(admin_user.id),
        topic="Discharge instructions",
        category="discharge",
    )

    response = client.get(
        "/api/v1/counselling-sessions",
        params={"patient_id": patient_a["id"]},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["topic"] == "Metformin administration"


def test_list_filters_by_category(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )
    create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(admin_user.id),
        topic="Smoking cessation",
        category="lifestyle",
    )

    response = client.get(
        "/api/v1/counselling-sessions",
        params={"patient_id": patient["id"], "category": "lifestyle"},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["topic"] == "Smoking cessation"


def test_list_requires_a_patient_id(client: TestClient, admin_user: User) -> None:
    response = client.get("/api/v1/counselling-sessions", headers=auth_header(admin_user))

    assert response.status_code == 422


# --- corrections -------------------------------------------------------------


def test_the_recorder_may_correct_their_own_session(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"understanding": "partially_understood"},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["understanding"] == "partially_understood"


def test_another_clinician_may_not_rewrite_the_session(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """A counselling record is a signed account of a conversation. A third
    party silently rewriting it would destroy its value as evidence — so this
    is a 403, not a 404: the caller has already proven they can see it."""

    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"summary": "Something else entirely."},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(doctor_user)
            ),
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"


def test_an_admin_may_correct_any_session(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )
    body = create_counselling_session(
        client,
        auth_header(doctor_user),
        patient_id=patient["id"],
        counsellor_id=str(doctor_user.id),
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"topic": "Metformin administration (corrected)"},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["topic"] == "Metformin administration (corrected)"


def test_partial_update_leaves_untouched_fields_alone(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"duration_minutes": 30},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["duration_minutes"] == 30
    assert updated["topic"] == "Metformin administration"
    assert updated["summary"] == body["summary"]


def test_a_required_field_cannot_be_cleared(client: TestClient, admin_user: User) -> None:
    """The session cannot exist without its topic, summary or counsellor. An
    explicit null must be a typed 400, not a database constraint failure."""

    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    for payload in ({"topic": None}, {"summary": None}, {"counsellor_id": None}):
        response = client.patch(
            f"/api/v1/counselling-sessions/{body['id']}",
            json={
                **payload,
                "version": current_version(
                    client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
                ),
            },
            headers=auth_header(admin_user),
        )
        assert response.status_code == 400, payload
        assert response.json()["error_code"] == "invalid_counselling_data"


def test_clearing_an_optional_field_is_allowed(client: TestClient, admin_user: User) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"materials_provided": None, "duration_minutes": None},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["materials_provided"] is None
    assert response.json()["duration_minutes"] is None


def test_turning_on_follow_up_reuses_the_notes_already_stored(
    client: TestClient, admin_user: User
) -> None:
    """The follow-up rule runs against the merged row: an update that only
    flips the flag may be relying on notes that are already recorded."""

    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(admin_user.id),
        follow_up_required=True,
        follow_up_notes="Check inhaler technique next time.",
    )
    client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"follow_up_required": False},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"follow_up_required": True},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["follow_up_notes"] == "Check inhaler technique next time."


def test_clearing_the_follow_up_notes_while_flagged_is_rejected(
    client: TestClient, admin_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        counsellor_id=str(admin_user.id),
        follow_up_required=True,
        follow_up_notes="Check inhaler technique next time.",
    )

    response = client.patch(
        f"/api/v1/counselling-sessions/{body['id']}",
        json={
            **{"follow_up_notes": None},
            "version": current_version(
                client, f"/api/v1/counselling-sessions/{body['id']}", auth_header(admin_user)
            ),
        },
        headers=auth_header(admin_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "invalid_counselling_data"


# --- authorization -----------------------------------------------------------


def test_doctor_can_record_for_a_patient_they_treat(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
    )

    body = create_counselling_session(
        client,
        auth_header(doctor_user),
        patient_id=patient["id"],
        counsellor_id=str(doctor_user.id),
    )

    assert body["patient_id"] == patient["id"]


def test_doctor_cannot_record_for_an_unrelated_patient(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))

    response = client.post(
        "/api/v1/counselling-sessions",
        json={
            "patient_id": patient["id"],
            "topic": "Diet",
            "category": "diet",
            "format": "in_person",
            "session_date": datetime.now(UTC).isoformat(),
            "counsellor_id": str(doctor_user.id),
            "summary": "Discussed sodium intake.",
            "understanding": "understood",
        },
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_an_unrelated_doctor_gets_not_found_not_forbidden(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    patient = create_patient(client, auth_header(admin_user))
    body = create_counselling_session(
        client, auth_header(admin_user), patient_id=patient["id"], counsellor_id=str(admin_user.id)
    )

    response = client.get(
        f"/api/v1/counselling-sessions/{body['id']}", headers=auth_header(doctor_user)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "counselling_session_not_found"


def test_unknown_session_returns_404(client: TestClient, admin_user: User) -> None:
    response = client.get(
        f"/api/v1/counselling-sessions/{uuid.uuid4()}", headers=auth_header(admin_user)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "counselling_session_not_found"
