"""Clinical document tests: manual authoring, the state machine, human
review, and concurrent-transition safety (Phase 2 spec Sections 10-12)."""

from __future__ import annotations

import threading
import uuid

from fastapi.testclient import TestClient

from app.models.enums import ClinicalDocumentStatus, EncounterStatus, UserRole
from app.models.user import User
from app.services.clinical_document_service import ClinicalDocumentService
from tests.conftest import auth_header
from tests.helpers import create_document, create_encounter, create_patient
from tests.raw_factories import make_clinical_document, make_encounter, make_patient, make_user


def _make_encounter(client: TestClient, admin_user: User, doctor_user: User) -> dict:
    patient = create_patient(client, auth_header(admin_user))
    return create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )


# --- create -----------------------------------------------------------------


def test_doctor_can_create_clinical_document(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    body = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    assert body["status"] == "drafted"
    assert body["version"] == 1
    assert body["authored_by_id"] == str(doctor_user.id)


def test_admin_cannot_create_clinical_document(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)

    response = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={"document_type": "soap_note", "content": "..."},
        headers=auth_header(admin_user),
    )

    assert response.status_code == 403


def test_create_document_for_completed_encounter_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "completed"},
        headers=auth_header(doctor_user),
    )

    response = client.post(
        f"/api/v1/encounters/{encounter['id']}/clinical-documents",
        json={"document_type": "soap_note", "content": "..."},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


# --- editing while drafted ---------------------------------------------------


def test_doctor_can_edit_content_while_drafted(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    response = client.patch(
        f"/api/v1/clinical-documents/{document['id']}",
        json={"content": "Revised content.", "version": document["version"]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "Revised content."
    assert body["version"] == 2


def test_edit_with_stale_version_returns_409(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    response = client.patch(
        f"/api/v1/clinical-documents/{document['id']}",
        json={"content": "Revised content.", "version": document["version"] + 5},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "concurrent_modification"


# --- state machine ------------------------------------------------------------


def test_full_valid_lifecycle_submit_then_finalize(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "pending_review"

    finalized = client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": submitted.json()["version"]},
        headers=auth_header(doctor_user),
    )
    assert finalized.status_code == 200
    assert finalized.json()["status"] == "finalized"
    assert finalized.json()["reviewed_by_id"] == str(doctor_user.id)


def test_reject_requires_a_reason_and_allows_reopen(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    ).json()

    rejected = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reject",
        json={"version": submitted["version"], "reason": "Missing vitals."},
        headers=auth_header(doctor_user),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["rejection_reason"] == "Missing vitals."

    reopened = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reopen",
        json={"version": rejected.json()["version"]},
        headers=auth_header(doctor_user),
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "drafted"
    assert reopened.json()["rejection_reason"] is None


def test_reject_with_empty_reason_is_rejected_by_validation(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reject",
        json={"version": submitted["version"], "reason": ""},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 422


def test_reject_with_whitespace_only_reason_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """Schema-level min_length only rejects a truly empty string; the
    service layer additionally strips and re-checks (Section 12: "an empty
    rejection reason defeats the purpose")."""

    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reject",
        json={"version": submitted["version"], "reason": "   "},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 400
    assert response.json()["error_code"] == "rejection_reason_required"


def test_invalid_transition_drafted_to_finalized_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_finalized_document_is_terminal(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    submitted = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    ).json()
    finalized = client.post(
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        json={"version": submitted["version"]},
        headers=auth_header(doctor_user),
    ).json()

    response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/reject",
        json={"version": finalized["version"], "reason": "too late"},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


def test_editing_a_pending_review_document_is_rejected(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])
    client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(doctor_user),
    )

    response = client.patch(
        f"/api/v1/clinical-documents/{document['id']}",
        json={"content": "sneaky edit", "version": document["version"] + 1},
        headers=auth_header(doctor_user),
    )

    assert response.status_code == 409
    assert response.json()["error_code"] == "invalid_state_transition"


# --- authorization / IDOR ----------------------------------------------------


def test_admin_has_read_only_access_to_documents(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    get_response = client.get(
        f"/api/v1/clinical-documents/{document['id']}", headers=auth_header(admin_user)
    )
    assert get_response.status_code == 200

    submit_response = client.post(
        f"/api/v1/clinical-documents/{document['id']}/submit",
        json={"version": document["version"]},
        headers=auth_header(admin_user),
    )
    assert submit_response.status_code == 403


def test_unassigned_doctor_cannot_access_document_idor(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    encounter = _make_encounter(client, admin_user, doctor_user)
    document = create_document(client, auth_header(doctor_user), encounter_id=encounter["id"])

    register_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"doctor.b.{uuid.uuid4().hex[:8]}@mediflow.example.com",
            "password": "AnotherStrongPass1",
            "full_name": "Dr. B",
            "role": "doctor",
        },
    )
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": register_response.json()["email"], "password": "AnotherStrongPass1"},
    )
    other_doctor_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}

    response = client.get(
        f"/api/v1/clinical-documents/{document['id']}", headers=other_doctor_headers
    )

    # get_document() delegates its access-scoping check to
    # get_scoped_encounter() on the document's parent encounter, so an
    # unassigned doctor sees the same "encounter_not_found" 404 an
    # unassigned doctor would get requesting the encounter directly — a
    # single, reused scoping choke point rather than a second, duplicated
    # check (Section 8).
    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_get_nonexistent_document_returns_404(client: TestClient, doctor_user: User) -> None:
    response = client.get(
        f"/api/v1/clinical-documents/{uuid.uuid4()}", headers=auth_header(doctor_user)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "clinical_document_not_found"


# --- concurrent-transition race (Phase 2 spec Section 11) -------------------


def test_concurrent_finalize_and_reject_race_only_one_wins(
    raw_session_factory,
) -> None:
    """The single most important state-machine test in Phase 2: two
    requests attempting to transition the SAME document at the same time
    must not both succeed and must not corrupt state.

    This uses two independent, genuinely concurrent database
    transactions/connections (Phase 2 spec Section 25 — "real concurrent
    execution", not a sleep-based approximation) racing to transition a
    document that starts in ``pending_review``: one thread calls
    ``finalize``, the other calls ``reject``. Exactly one must succeed;
    the other must get ``ConcurrentModificationError`` (409), and the
    document's final version must have advanced by exactly one step (not
    two, and not zero) — proving the optimistic ``version`` column
    (Section 11) serializes the two writers rather than one silently
    clobbering the other.
    """

    setup_session = raw_session_factory()
    doctor = make_user(setup_session, role=UserRole.DOCTOR)
    patient = make_patient(setup_session, created_by_id=doctor.id)
    encounter = make_encounter(
        setup_session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    document = make_clinical_document(
        setup_session,
        encounter_id=encounter.id,
        authored_by_id=doctor.id,
        status=ClinicalDocumentStatus.PENDING_REVIEW,
        version=1,
    )
    document_id = document.id
    setup_session.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _attempt(name: str, action: str) -> None:
        session = raw_session_factory()
        try:
            # Re-fetch the current user row in *this* session/connection —
            # ORM instances are not shared safely across sessions.
            service = ClinicalDocumentService(session)
            local_doctor = session.get(type(doctor), doctor.id)
            barrier.wait()  # line both threads up right before the write
            try:
                if action == "finalize":
                    service.finalize(document_id, expected_version=1, current_user=local_doctor)
                else:
                    service.reject(
                        document_id,
                        expected_version=1,
                        reason="Concurrent rejection attempt.",
                        current_user=local_doctor,
                    )
                session.commit()
                results[name] = "success"
            except Exception as exc:  # noqa: BLE001 - capturing for cross-thread assertion
                session.rollback()
                results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(target=_attempt, args=("finalize", "finalize"))
    thread_b = threading.Thread(target=_attempt, args=("reject", "reject"))
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=10)
    thread_b.join(timeout=10)

    outcomes = list(results.values())
    successes = [outcome for outcome in outcomes if outcome == "success"]
    failures = [outcome for outcome in outcomes if not isinstance(outcome, str)]

    assert len(successes) == 1, f"expected exactly one winner, got: {results}"
    assert len(failures) == 1, f"expected exactly one loser, got: {results}"
    assert type(failures[0]).__name__ == "ConcurrentModificationError"

    verify_session = raw_session_factory()
    from app.models.clinical_document import ClinicalDocument

    final_document = verify_session.get(ClinicalDocument, document_id)
    assert final_document is not None
    assert final_document.version == 2  # exactly one successful transition landed
    assert final_document.status in (
        ClinicalDocumentStatus.FINALIZED,
        ClinicalDocumentStatus.REJECTED,
    )
    # Whichever action's name is in `successes` must match the final status.
    winner = results["finalize"] == "success"
    if winner:
        assert final_document.status is ClinicalDocumentStatus.FINALIZED
    else:
        assert final_document.status is ClinicalDocumentStatus.REJECTED
