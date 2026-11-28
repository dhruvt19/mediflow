"""Phase 4 integration tests: real PostgreSQL Records Retrieval.

Covers authorized retrieval, missing/optional records, deterministic
ordering, query-count / N+1 protection, doctor/admin scoping, IDOR /
cross-resource isolation, workflow integration, idempotent start after
retrieval has run, and concurrent read isolation.

Synthetic / de-identified fixtures only — no real patient data.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.exceptions import EncounterNotFoundError, IntakeRecordNotFoundError
from app.models.enums import ClinicalDocumentStatus, EncounterStatus, UserRole
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.orchestration.runtime import GraphRuntime
from app.orchestration.state import WorkflowStage, WorkflowState
from app.services.records_retrieval_service import RealRecordsRetrievalService
from tests.conftest import auth_header
from tests.helpers import (
    create_appointment,
    create_document,
    create_encounter,
    create_intake,
    create_patient,
    submit_and_finalize_document,
)
from tests.raw_factories import make_encounter, make_intake_record, make_patient, make_user


def _retrieval_state(
    *,
    encounter_id: str,
    patient_id: str,
    intake_id: str,
    actor_id: str,
) -> WorkflowState:
    return WorkflowState(
        workflow_id=str(compute_workflow_id(uuid.UUID(encounter_id))),
        encounter_id=encounter_id,
        patient_id=patient_id,
        intake_id=intake_id,
        actor_id=actor_id,
        clinical_document_id=None,
        current_stage=WorkflowStage.RECORDS_RETRIEVAL.value,
        human_review_decision=None,
        correlation_id=None,
        error=None,
    )


def _ready_encounter(client: TestClient, admin_user: User, doctor_user: User) -> dict:
    patient = create_patient(
        client,
        auth_header(admin_user),
        first_name="Synthetic",
        last_name=f"Patient-{uuid.uuid4().hex[:6]}",
    )
    encounter = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
        reason="Synthetic Phase 4 retrieval encounter",
    )
    status_response = client.patch(
        f"/api/v1/encounters/{encounter['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    assert status_response.status_code == 200
    intake = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter["id"],
        structured_fields={"chief_complaint": "Synthetic headache", "allergies": "None"},
    )
    return {"patient": patient, "encounter": encounter, "intake": intake}


def _second_doctor(client: TestClient, admin_headers: dict[str, str]) -> dict[str, str]:
    email = f"doctor.{uuid.uuid4().hex[:8]}@mediflow.example.com"
    register = client.post(
        "/api/v1/auth/register",
        headers=admin_headers,
        json={
            "email": email,
            "password": "AnotherStrongPass1",
            "full_name": "Dr. Synthetic B",
            "role": "doctor",
        },
    )
    assert register.status_code == 201, register.text
    login = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "AnotherStrongPass1"},
    )
    body = login.json()
    return {
        "Authorization": f"Bearer {body['access_token']}",
        "user_id": register.json()["id"],
    }


# --- happy path / associated records ---------------------------------------


def test_retrieve_assigned_encounter_patient_and_intake(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    result = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=bundle["encounter"]["id"],
            patient_id=bundle["patient"]["id"],
            intake_id=bundle["intake"]["id"],
            actor_id=str(doctor_user.id),
        )
    )

    assert result["mock"] is False
    assert result["source"] == "postgresql"
    assert result["patient_context"]["id"] == bundle["patient"]["id"]
    assert result["patient_context"]["first_name"] == "Synthetic"
    assert "phone_number" not in result["patient_context"]
    assert result["encounter_context"]["id"] == bundle["encounter"]["id"]
    assert result["encounter_context"]["assigned_doctor_id"] == str(doctor_user.id)
    assert result["intake_context"]["id"] == bundle["intake"]["id"]
    assert result["intake_context"]["structured_fields"]["chief_complaint"] == "Synthetic headache"
    assert result["clinical_documents"] == []
    assert result["appointments"] == []
    json.dumps(result)


def test_retrieve_finalized_documents_and_encounter_appointments_only(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    encounter_id = bundle["encounter"]["id"]
    doctor_headers = auth_header(doctor_user)

    drafted = create_document(
        client, doctor_headers, encounter_id=encounter_id, content="DRAFT-SYNTH"
    )
    pending = create_document(
        client, doctor_headers, encounter_id=encounter_id, content="PENDING-SYNTH"
    )
    client.post(
        f"/api/v1/clinical-documents/{pending['id']}/submit",
        json={"version": 1},
        headers=doctor_headers,
    )
    rejected = create_document(
        client, doctor_headers, encounter_id=encounter_id, content="REJECT-SYNTH"
    )
    submitted_rejected = client.post(
        f"/api/v1/clinical-documents/{rejected['id']}/submit",
        json={"version": 1},
        headers=doctor_headers,
    ).json()
    client.post(
        f"/api/v1/clinical-documents/{rejected['id']}/reject",
        json={"version": submitted_rejected["version"], "reason": "Synthetic rejection"},
        headers=doctor_headers,
    )

    first_final = create_document(
        client, doctor_headers, encounter_id=encounter_id, content="FINAL-SYNTH-1"
    )
    submit_and_finalize_document(client, doctor_headers, document_id=first_final["id"])
    second_final = create_document(
        client, doctor_headers, encounter_id=encounter_id, content="FINAL-SYNTH-2"
    )
    submit_and_finalize_document(client, doctor_headers, document_id=second_final["id"])

    linked = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=bundle["patient"]["id"],
        doctor_id=str(doctor_user.id),
        encounter_id=encounter_id,
        reason="Synthetic linked appointment",
    )
    later = datetime.now(UTC) + timedelta(days=3)
    create_appointment(
        client,
        auth_header(admin_user),
        patient_id=bundle["patient"]["id"],
        doctor_id=str(doctor_user.id),
        encounter_id=encounter_id,
        scheduled_start=later.isoformat(),
        scheduled_end=(later + timedelta(minutes=30)).isoformat(),
        reason="Synthetic later appointment",
    )
    unscoped_start = datetime.now(UTC) + timedelta(days=5)
    unscoped = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=bundle["patient"]["id"],
        doctor_id=str(doctor_user.id),
        encounter_id=None,
        scheduled_start=unscoped_start.isoformat(),
        scheduled_end=(unscoped_start + timedelta(minutes=30)).isoformat(),
        reason="Synthetic unscoped appointment",
    )

    result = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=encounter_id,
            patient_id=bundle["patient"]["id"],
            intake_id=bundle["intake"]["id"],
            actor_id=str(doctor_user.id),
        )
    )

    document_ids = [item["id"] for item in result["clinical_documents"]]
    assert drafted["id"] not in document_ids
    assert pending["id"] not in document_ids
    assert rejected["id"] not in document_ids
    assert first_final["id"] in document_ids
    assert second_final["id"] in document_ids
    assert all(
        item["status"] == ClinicalDocumentStatus.FINALIZED.value
        for item in result["clinical_documents"]
    )
    assert all("content" not in item for item in result["clinical_documents"])
    ordered = [(item["created_at"], item["id"]) for item in result["clinical_documents"]]
    assert ordered == sorted(ordered, reverse=True)

    appointment_ids = [item["id"] for item in result["appointments"]]
    assert linked["id"] in appointment_ids
    assert unscoped["id"] not in appointment_ids
    assert result["appointments"][0]["id"] == linked["id"]
    dumped = json.dumps(result)
    assert "FINAL-SYNTH" not in dumped
    assert "DRAFT-SYNTH" not in dumped


def test_missing_intake_fails_and_does_not_fabricate(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    with pytest.raises(IntakeRecordNotFoundError):
        RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=bundle["encounter"]["id"],
                patient_id=bundle["patient"]["id"],
                intake_id=str(uuid.uuid4()),
                actor_id=str(doctor_user.id),
            )
        )


# --- query count / N+1 -----------------------------------------------------


def test_retrieval_query_count_is_bounded_with_multiple_related_rows(
    client: TestClient, admin_user: User, doctor_user: User, db_session: Session
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    encounter_id = bundle["encounter"]["id"]
    doctor_headers = auth_header(doctor_user)
    for index in range(5):
        document = create_document(
            client,
            doctor_headers,
            encounter_id=encounter_id,
            content=f"SYNTH-DOC-{index}",
        )
        submit_and_finalize_document(client, doctor_headers, document_id=document["id"])
        start = datetime.now(UTC) + timedelta(days=1, hours=index)
        create_appointment(
            client,
            auth_header(admin_user),
            patient_id=bundle["patient"]["id"],
            doctor_id=str(doctor_user.id),
            encounter_id=encounter_id,
            scheduled_start=start.isoformat(),
            scheduled_end=(start + timedelta(minutes=20)).isoformat(),
            reason=f"Synthetic appointment {index}",
        )

    query_count = {"n": 0}

    def _count(*_args: object, **_kwargs: object) -> None:
        query_count["n"] += 1

    connection = db_session.connection()
    event.listen(connection, "before_cursor_execute", _count)
    try:
        result = RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=encounter_id,
                patient_id=bundle["patient"]["id"],
                intake_id=bundle["intake"]["id"],
                actor_id=str(doctor_user.id),
            )
        )
    finally:
        event.remove(connection, "before_cursor_execute", _count)

    assert len(result["clinical_documents"]) == 5
    assert len(result["appointments"]) == 5
    # 6 bounded reads (user, encounter, patient, intake, documents, appointments).
    # A few extra SAVEPOINT/transaction statements from the test harness are
    # tolerated; one-query-per-row would be well above this ceiling.
    assert query_count["n"] <= 10, f"unexpected query count (possible N+1): {query_count['n']}"


# --- authorization ---------------------------------------------------------


def test_doctor_can_retrieve_own_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    result = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=bundle["encounter"]["id"],
            patient_id=bundle["patient"]["id"],
            intake_id=bundle["intake"]["id"],
            actor_id=str(doctor_user.id),
        )
    )
    assert result["encounter_context"]["id"] == bundle["encounter"]["id"]


def test_doctor_cannot_retrieve_another_doctors_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle_a = _ready_encounter(client, admin_user, doctor_user)
    doctor_b = _second_doctor(client, auth_header(admin_user))
    with pytest.raises(EncounterNotFoundError):
        RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=bundle_a["encounter"]["id"],
                patient_id=bundle_a["patient"]["id"],
                intake_id=bundle_a["intake"]["id"],
                actor_id=str(doctor_b["user_id"]),
            )
        )


def test_admin_can_retrieve_any_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    result = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=bundle["encounter"]["id"],
            patient_id=bundle["patient"]["id"],
            intake_id=bundle["intake"]["id"],
            actor_id=str(admin_user.id),
        )
    )
    assert result["encounter_context"]["id"] == bundle["encounter"]["id"]


# --- IDOR / cross-resource -------------------------------------------------


def test_cross_resource_idor_cannot_leak_other_doctors_records(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle_a = _ready_encounter(client, admin_user, doctor_user)
    doctor_b = _second_doctor(client, auth_header(admin_user))
    patient_b = create_patient(
        client,
        auth_header(admin_user),
        first_name="SyntheticB",
        last_name=f"Other-{uuid.uuid4().hex[:6]}",
    )
    encounter_b = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        assigned_doctor_id=doctor_b["user_id"],
        reason="Synthetic encounter B",
    )
    client.patch(
        f"/api/v1/encounters/{encounter_b['id']}/status",
        json={"status": "in_progress"},
        headers={"Authorization": doctor_b["Authorization"]},
    )
    intake_b = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter_b["id"],
        structured_fields={"chief_complaint": "Synthetic B complaint"},
    )
    document_b = create_document(
        client,
        {"Authorization": doctor_b["Authorization"]},
        encounter_id=encounter_b["id"],
        content="SYNTH-B-SECRET",
    )
    submit_and_finalize_document(
        client, {"Authorization": doctor_b["Authorization"]}, document_id=document_b["id"]
    )
    appointment_b = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient_b["id"],
        doctor_id=doctor_b["user_id"],
        encounter_id=encounter_b["id"],
        reason="Synthetic B appointment",
    )

    # Doctor A retrieving Encounter A must not see any B identifiers,
    # even if those IDs are planted into workflow state.
    result = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=bundle_a["encounter"]["id"],
            patient_id=patient_b["id"],
            intake_id=bundle_a["intake"]["id"],
            actor_id=str(doctor_user.id),
        )
    )
    dumped = json.dumps(result)
    assert result["patient_context"]["id"] == bundle_a["patient"]["id"]
    assert result["intake_context"]["id"] == bundle_a["intake"]["id"]
    assert patient_b["id"] not in dumped
    assert intake_b["id"] not in dumped
    assert document_b["id"] not in dumped
    assert appointment_b["id"] not in dumped
    assert "SYNTH-B-SECRET" not in dumped
    assert "Synthetic B complaint" not in dumped

    result_b = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=encounter_b["id"],
            patient_id=patient_b["id"],
            intake_id=intake_b["id"],
            actor_id=str(doctor_b["user_id"]),
        )
    )
    assert result_b["patient_context"]["id"] == patient_b["id"]
    assert result_b["intake_context"]["id"] == intake_b["id"]
    assert result_b["clinical_documents"][0]["id"] == document_b["id"]
    assert result_b["appointments"][0]["id"] == appointment_b["id"]
    assert bundle_a["patient"]["id"] not in json.dumps(result_b)

    admin_on_b = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=encounter_b["id"],
            patient_id=patient_b["id"],
            intake_id=intake_b["id"],
            actor_id=str(admin_user.id),
        )
    )
    assert admin_on_b["encounter_context"]["id"] == encounter_b["id"]

    with pytest.raises(EncounterNotFoundError):
        RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=encounter_b["id"],
                patient_id=patient_b["id"],
                intake_id=intake_b["id"],
                actor_id=str(doctor_user.id),
            )
        )


def test_same_patient_two_encounters_does_not_leak_other_doctors_clinical_records(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    """Decision 60.1: one patient, two encounters, two doctors.

    Doctor A may see the shared patient's demographics through Encounter A,
    but must not receive intake / finalized documents / appointments that
    belong to Doctor B's encounter for that same patient.
    """

    doctor_b = _second_doctor(client, auth_header(admin_user))
    patient = create_patient(
        client,
        auth_header(admin_user),
        first_name="SyntheticShared",
        last_name=f"BothDocs-{uuid.uuid4().hex[:6]}",
    )
    encounter_a = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
        reason="Synthetic shared-patient encounter A",
    )
    encounter_b = create_encounter(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        assigned_doctor_id=doctor_b["user_id"],
        reason="Synthetic shared-patient encounter B",
    )
    client.patch(
        f"/api/v1/encounters/{encounter_a['id']}/status",
        json={"status": "in_progress"},
        headers=auth_header(doctor_user),
    )
    client.patch(
        f"/api/v1/encounters/{encounter_b['id']}/status",
        json={"status": "in_progress"},
        headers={"Authorization": doctor_b["Authorization"]},
    )
    intake_a = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter_a["id"],
        structured_fields={"chief_complaint": "Synthetic A-only complaint"},
    )
    intake_b = create_intake(
        client,
        auth_header(admin_user),
        encounter_id=encounter_b["id"],
        structured_fields={"chief_complaint": "Synthetic B-only complaint"},
    )
    document_a = create_document(
        client,
        auth_header(doctor_user),
        encounter_id=encounter_a["id"],
        content="SYNTH-A-ONLY-CONTENT",
    )
    submit_and_finalize_document(client, auth_header(doctor_user), document_id=document_a["id"])
    document_b = create_document(
        client,
        {"Authorization": doctor_b["Authorization"]},
        encounter_id=encounter_b["id"],
        content="SYNTH-B-ONLY-CONTENT",
    )
    submit_and_finalize_document(
        client, {"Authorization": doctor_b["Authorization"]}, document_id=document_b["id"]
    )
    start_a = datetime.now(UTC) + timedelta(days=2)
    appointment_a = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=str(doctor_user.id),
        encounter_id=encounter_a["id"],
        scheduled_start=start_a.isoformat(),
        scheduled_end=(start_a + timedelta(minutes=20)).isoformat(),
        reason="Synthetic A-only appointment",
    )
    start_b = datetime.now(UTC) + timedelta(days=4)
    appointment_b = create_appointment(
        client,
        auth_header(admin_user),
        patient_id=patient["id"],
        doctor_id=doctor_b["user_id"],
        encounter_id=encounter_b["id"],
        scheduled_start=start_b.isoformat(),
        scheduled_end=(start_b + timedelta(minutes=20)).isoformat(),
        reason="Synthetic B-only appointment",
    )

    result_a = RealRecordsRetrievalService().retrieve(
        _retrieval_state(
            encounter_id=encounter_a["id"],
            patient_id=patient["id"],
            intake_id=intake_a["id"],
            actor_id=str(doctor_user.id),
        )
    )
    dumped_a = json.dumps(result_a)
    assert result_a["patient_context"]["id"] == patient["id"]
    assert result_a["encounter_context"]["id"] == encounter_a["id"]
    assert result_a["intake_context"]["id"] == intake_a["id"]
    assert result_a["intake_context"]["structured_fields"]["chief_complaint"] == (
        "Synthetic A-only complaint"
    )
    assert [item["id"] for item in result_a["clinical_documents"]] == [document_a["id"]]
    assert [item["id"] for item in result_a["appointments"]] == [appointment_a["id"]]
    assert encounter_b["id"] not in dumped_a
    assert intake_b["id"] not in dumped_a
    assert document_b["id"] not in dumped_a
    assert appointment_b["id"] not in dumped_a
    assert "Synthetic B-only complaint" not in dumped_a
    assert "SYNTH-B-ONLY-CONTENT" not in dumped_a
    assert "content" not in result_a["clinical_documents"][0]

    with pytest.raises(EncounterNotFoundError):
        RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=encounter_b["id"],
                patient_id=patient["id"],
                intake_id=intake_b["id"],
                actor_id=str(doctor_user.id),
            )
        )


def test_nonexistent_encounter_is_non_disclosing_404(
    doctor_user: User,
) -> None:
    with pytest.raises(EncounterNotFoundError):
        RealRecordsRetrievalService().retrieve(
            _retrieval_state(
                encounter_id=str(uuid.uuid4()),
                patient_id=str(uuid.uuid4()),
                intake_id=str(uuid.uuid4()),
                actor_id=str(doctor_user.id),
            )
        )


def test_unassigned_doctor_cannot_start_workflow_for_other_encounter(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    doctor_b = _second_doctor(client, auth_header(admin_user))
    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": bundle["encounter"]["id"]},
        headers={"Authorization": doctor_b["Authorization"]},
    )
    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


def test_workflow_id_guess_cannot_bypass_scope(
    client: TestClient, admin_user: User, doctor_user: User
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    start = client.post(
        "/api/v1/workflows",
        json={"encounter_id": bundle["encounter"]["id"]},
        headers=auth_header(doctor_user),
    )
    assert start.status_code == 201
    doctor_b = _second_doctor(client, auth_header(admin_user))
    guessed = compute_workflow_id(uuid.UUID(bundle["encounter"]["id"]))
    response = client.get(
        f"/api/v1/workflows/{guessed}",
        headers={"Authorization": doctor_b["Authorization"]},
    )
    assert response.status_code == 404
    assert response.json()["error_code"] == "encounter_not_found"


# --- workflow integration / idempotency ------------------------------------


def test_workflow_start_persists_real_records_context(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    doctor_headers = auth_header(doctor_user)
    document = create_document(
        client, doctor_headers, encounter_id=bundle["encounter"]["id"], content="SYNTH-WF"
    )
    submit_and_finalize_document(client, doctor_headers, document_id=document["id"])

    response = client.post(
        "/api/v1/workflows",
        json={"encounter_id": bundle["encounter"]["id"]},
        headers=doctor_headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "waiting_for_human_review"
    assert response.json()["current_stage"] == "human_review"

    workflow_id = compute_workflow_id(uuid.UUID(bundle["encounter"]["id"]))
    snapshot = _shared_graph_runtime.get_state(workflow_id=workflow_id)
    records = snapshot.values["records_context"]
    assert records["mock"] is False
    assert records["encounter_context"]["id"] == bundle["encounter"]["id"]
    assert records["patient_context"]["id"] == bundle["patient"]["id"]
    assert records["intake_context"]["id"] == bundle["intake"]["id"]
    assert records["clinical_documents"][0]["id"] == document["id"]
    assert "content" not in records["clinical_documents"][0]
    assert snapshot.values["knowledge_context"]["mock"] is False
    assert snapshot.values["documentation_context"]["mock"] is False
    assert snapshot.next == ("human_review",)


def test_idempotent_workflow_start_does_not_re_run_after_retrieval(
    client: TestClient,
    admin_user: User,
    doctor_user: User,
    _shared_graph_runtime: GraphRuntime,
) -> None:
    bundle = _ready_encounter(client, admin_user, doctor_user)
    key = str(uuid.uuid4())
    headers = {**auth_header(doctor_user), "Idempotency-Key": key}
    payload = {"encounter_id": bundle["encounter"]["id"]}

    first = client.post("/api/v1/workflows", json=payload, headers=headers)
    workflow_id = compute_workflow_id(uuid.UUID(bundle["encounter"]["id"]))
    first_records = _shared_graph_runtime.get_state(workflow_id=workflow_id).values[
        "records_context"
    ]

    second = client.post("/api/v1/workflows", json=payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()
    second_records = _shared_graph_runtime.get_state(workflow_id=workflow_id).values[
        "records_context"
    ]
    assert second_records == first_records


# --- concurrency -----------------------------------------------------------


def test_concurrent_retrievals_do_not_share_mutable_state(
    raw_session_factory,
) -> None:
    setup = raw_session_factory()
    doctor_a = make_user(setup, role=UserRole.DOCTOR, full_name="Dr. Synthetic A")
    doctor_b = make_user(setup, role=UserRole.DOCTOR, full_name="Dr. Synthetic B")
    patient_a = make_patient(setup, created_by_id=doctor_a.id)
    patient_b = make_patient(setup, created_by_id=doctor_b.id)
    encounter_a = make_encounter(
        setup,
        patient_id=patient_a.id,
        assigned_doctor_id=doctor_a.id,
        created_by_id=doctor_a.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    encounter_b = make_encounter(
        setup,
        patient_id=patient_b.id,
        assigned_doctor_id=doctor_b.id,
        created_by_id=doctor_b.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    intake_a = make_intake_record(setup, encounter_id=encounter_a.id, recorded_by_id=doctor_a.id)
    intake_b = make_intake_record(setup, encounter_id=encounter_b.id, recorded_by_id=doctor_b.id)
    setup.close()

    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def _run(
        name: str,
        encounter_id: uuid.UUID,
        patient_id: uuid.UUID,
        intake_id: uuid.UUID,
        actor_id: uuid.UUID,
    ) -> None:
        session = raw_session_factory()
        try:
            service = RealRecordsRetrievalService(session_factory=lambda: session)
            barrier.wait()
            results[name] = service.retrieve(
                _retrieval_state(
                    encounter_id=str(encounter_id),
                    patient_id=str(patient_id),
                    intake_id=str(intake_id),
                    actor_id=str(actor_id),
                )
            )
        except Exception as exc:  # noqa: BLE001 - captured for cross-thread assertion
            results[name] = exc
        finally:
            session.close()

    thread_a = threading.Thread(
        target=_run,
        args=("a", encounter_a.id, patient_a.id, intake_a.id, doctor_a.id),
    )
    thread_b = threading.Thread(
        target=_run,
        args=("b", encounter_b.id, patient_b.id, intake_b.id, doctor_b.id),
    )
    thread_a.start()
    thread_b.start()
    thread_a.join(timeout=20)
    thread_b.join(timeout=20)

    assert not thread_a.is_alive()
    assert not thread_b.is_alive()
    result_a = results["a"]
    result_b = results["b"]
    assert isinstance(result_a, dict)
    assert isinstance(result_b, dict)
    assert result_a["encounter_context"]["id"] == str(encounter_a.id)
    assert result_b["encounter_context"]["id"] == str(encounter_b.id)
    assert result_a["patient_context"]["id"] != result_b["patient_context"]["id"]
