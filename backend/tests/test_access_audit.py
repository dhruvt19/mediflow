"""AUD-007 access audit against PostgreSQL: reads, denials and the admin export.

Each test drives the real API through the shared ``client`` fixture and then
reads ``audit_events`` directly. Denial events are written by
``AccessAuditMiddleware`` through ``app.db.session.SessionLocal`` - which the
``db_session`` fixture rebinds to this test's SAVEPOINT connection - so they
are visible here and rolled back with everything else.

Two tests deliberately run without that fixture, with a production-shaped
``get_db`` (a fresh session per request, closed without a commit), to prove the
events really are committed rather than merely flushed into a transaction
that production would roll back.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app.api.v1.endpoints.audit_events as audit_endpoints
import app.db.session as app_db_session
from app.core.access_audit import ACCESS_METADATA_KEYS, route_entity_id
from app.dependencies.db import get_db
from app.main import app
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, AuditOutcome, UserRole
from app.models.user import User
from app.services.access_audit_service import AccessAuditService
from tests.committed_cleanup import (
    committed_state,  # noqa: F401  (pytest fixture, used by name)
    shared_admin,
)
from tests.conftest import TEST_PASSWORD, TestingSessionLocal, _make_user, auth_header
from tests.helpers import (
    create_counselling_session,
    create_document,
    create_encounter,
    create_intake,
    create_medication_record,
    create_patient,
    upload_patient_file,
)
from tests.raw_factories import make_encounter, make_patient

_ALLOWED_METADATA = ACCESS_METADATA_KEYS | {"correlation_id"}


def _events(session: Session, *, action: str, entity_id: str | uuid.UUID) -> list[AuditEvent]:
    return list(
        session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == action, AuditEvent.entity_id == uuid.UUID(str(entity_id))
            )
        )
    )


def _one(session: Session, *, action: str, entity_id: str | uuid.UUID) -> AuditEvent:
    events = _events(session, action=action, entity_id=entity_id)
    assert len(events) == 1, [e.action for e in events]
    assert set(events[0].event_metadata) <= _ALLOWED_METADATA
    return events[0]


@pytest.fixture
def other_doctor(db_session: Session) -> User:
    return _make_user(
        db_session,
        email=f"other.{uuid.uuid4().hex[:8]}@mediflow.example.com",
        password=TEST_PASSWORD,
        role=UserRole.DOCTOR,
        full_name="Dr. Unrelated",
    )


@pytest.fixture
def chart(client: TestClient, admin_user: User, doctor_user: User) -> dict[str, dict]:
    """A patient treated by ``doctor_user`` with one of every record type."""

    admin = auth_header(admin_user)
    patient = create_patient(client, admin)
    encounter = create_encounter(
        client, admin, patient_id=patient["id"], assigned_doctor_id=str(doctor_user.id)
    )
    return {
        "patient": patient,
        "encounter": encounter,
        "intake": create_intake(client, admin, encounter_id=encounter["id"]),
        "document": create_document(client, auth_header(doctor_user), encounter_id=encounter["id"]),
        "medication": create_medication_record(client, admin, patient_id=patient["id"]),
        "counselling": create_counselling_session(
            client, admin, patient_id=patient["id"], counsellor_id=str(doctor_user.id)
        ),
        "file": upload_patient_file(client, admin, patient_id=patient["id"]),
    }


# --- reads -------------------------------------------------------------------


def test_detail_reads_are_audited_once_with_identifier_only_metadata(
    client: TestClient, db_session: Session, doctor_user: User, chart: dict[str, dict]
) -> None:
    headers = auth_header(doctor_user)
    patient_id = chart["patient"]["id"]
    reads = [
        (f"/api/v1/patients/{patient_id}", "patient.viewed", patient_id, {}),
        (
            f"/api/v1/encounters/{chart['encounter']['id']}",
            "encounter.viewed",
            chart["encounter"]["id"],
            {"patient_id": patient_id},
        ),
        (
            f"/api/v1/clinical-documents/{chart['document']['id']}",
            "clinical_document.viewed",
            chart["document"]["id"],
            {"encounter_id": chart["encounter"]["id"]},
        ),
        (
            f"/api/v1/encounters/{chart['encounter']['id']}/intake-records/{chart['intake']['id']}",
            "intake_record.viewed",
            chart["intake"]["id"],
            {"encounter_id": chart["encounter"]["id"]},
        ),
        (
            f"/api/v1/medication-records/{chart['medication']['id']}",
            "medication_record.viewed",
            chart["medication"]["id"],
            {"patient_id": patient_id},
        ),
        (
            f"/api/v1/counselling-sessions/{chart['counselling']['id']}",
            "counselling_session.viewed",
            chart["counselling"]["id"],
            {"patient_id": patient_id},
        ),
        (
            f"/api/v1/patient-files/{chart['file']['id']}",
            "patient_file.metadata_viewed",
            chart["file"]["id"],
            {"patient_id": patient_id},
        ),
        (
            f"/api/v1/patient-files/{chart['file']['id']}/content",
            "patient_file.downloaded",
            chart["file"]["id"],
            {"patient_id": patient_id},
        ),
    ]
    for path, action, entity_id, expected in reads:
        response = client.get(path, headers=headers)
        assert response.status_code == 200, (path, response.text)

        event = _one(db_session, action=action, entity_id=entity_id)
        assert event.actor_id == doctor_user.id
        assert event.outcome is AuditOutcome.SUCCESS
        metadata = dict(event.event_metadata)
        uuid.UUID(metadata.pop("correlation_id"))
        assert metadata == expected, action


def test_patient_scoped_lists_write_one_event_with_a_count_not_one_per_row(
    client: TestClient, db_session: Session, admin_user: User, chart: dict[str, dict]
) -> None:
    headers = auth_header(admin_user)
    patient_id = chart["patient"]["id"]
    encounter_id = chart["encounter"]["id"]
    create_medication_record(client, headers, patient_id=patient_id, name="Lisinopril")
    lists = [
        (
            "/api/v1/medication-records",
            {"patient_id": patient_id},
            patient_id,
            2,
            "patient.medication_history_viewed",
        ),
        (
            "/api/v1/counselling-sessions",
            {"patient_id": patient_id},
            patient_id,
            1,
            "patient.counselling_history_viewed",
        ),
        (f"/api/v1/patients/{patient_id}/files", {}, patient_id, 1, "patient.files_listed"),
        (
            f"/api/v1/encounters/{encounter_id}/intake-records",
            {},
            encounter_id,
            1,
            "encounter.intake_records_listed",
        ),
        (
            f"/api/v1/encounters/{encounter_id}/clinical-documents",
            {},
            encounter_id,
            1,
            "encounter.clinical_documents_listed",
        ),
    ]
    for path, params, entity_id, count, action in lists:
        response = client.get(path, params=params, headers=headers)
        assert response.status_code == 200, (path, response.text)
        assert len(response.json()["items"]) == count

        event = _one(db_session, action=action, entity_id=entity_id)
        assert event.actor_id == admin_user.id
        assert event.event_metadata["result_count"] == count
        # No per-row events: the rows themselves were not "viewed".
    assert (
        _events(db_session, action="medication_record.viewed", entity_id=chart["medication"]["id"])
        == []
    )


def test_unscoped_lists_and_the_audit_log_itself_are_not_audited(
    client: TestClient, db_session: Session, admin_user: User, chart: dict[str, dict]
) -> None:
    headers = auth_header(admin_user)
    before = db_session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.actor_id == admin_user.id)
    )

    for path in (
        "/api/v1/patients",
        "/api/v1/encounters",
        "/api/v1/clinical-documents",
        "/api/v1/audit-events",
    ):
        assert client.get(path, headers=headers).status_code == 200, path

    after = db_session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.actor_id == admin_user.id)
    )
    assert after == before


def test_a_read_whose_audit_write_fails_returns_no_patient_data(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    admin_user: User,
    chart: dict[str, dict],
) -> None:
    def refuse(self, **kwargs) -> None:  # noqa: ANN001
        raise RuntimeError("audit store down")

    monkeypatch.setattr("app.services.access_audit_service.AuditService.record", refuse)
    strict = TestClient(app, raise_server_exceptions=False)

    response = strict.get(
        f"/api/v1/patients/{chart['patient']['id']}", headers=auth_header(admin_user)
    )

    assert response.status_code == 500
    assert chart["patient"]["last_name"] not in response.text


# --- denials -----------------------------------------------------------------


def test_out_of_scope_reads_are_audited_as_denials_with_unchanged_404s(
    client: TestClient,
    db_session: Session,
    other_doctor: User,
    chart: dict[str, dict],
) -> None:
    headers = auth_header(other_doctor)
    patient_id = chart["patient"]["id"]
    probes = [
        (
            f"/api/v1/patients/{patient_id}",
            {},
            "patient_not_found",
            "patient.access_denied",
            "patient",
            patient_id,
        ),
        (
            f"/api/v1/encounters/{chart['encounter']['id']}",
            {},
            "encounter_not_found",
            "encounter.access_denied",
            "encounter",
            chart["encounter"]["id"],
        ),
        (
            f"/api/v1/clinical-documents/{chart['document']['id']}",
            {},
            "encounter_not_found",
            "clinical_document.access_denied",
            "clinical_document",
            chart["document"]["id"],
        ),
        (
            f"/api/v1/medication-records/{chart['medication']['id']}",
            {},
            "medication_record_not_found",
            "medication_record.access_denied",
            "medication_record",
            chart["medication"]["id"],
        ),
        (
            f"/api/v1/counselling-sessions/{chart['counselling']['id']}",
            {},
            "counselling_session_not_found",
            "counselling_session.access_denied",
            "counselling_session",
            chart["counselling"]["id"],
        ),
        (
            f"/api/v1/patient-files/{chart['file']['id']}/content",
            {},
            "patient_file_not_found",
            "patient_file.access_denied",
            "patient_file",
            chart["file"]["id"],
        ),
    ]
    for path, params, error_code, action, entity_type, entity_id in probes:
        response = client.get(path, params=params, headers=headers)
        assert response.status_code == 404, path
        assert response.json()["error_code"] == error_code

        event = _one(db_session, action=action, entity_id=entity_id)
        assert (event.actor_id, event.entity_type) == (other_doctor.id, entity_type)
        assert event.outcome is AuditOutcome.FAILURE
        assert event.event_metadata["reason"] == "out_of_scope"
        assert event.event_metadata["http_status"] == 404
        assert event.event_metadata["method"] == "GET"

    # A patient-scoped history the caller may not see: denied at the patient.
    response = client.get(
        "/api/v1/medication-records", params={"patient_id": patient_id}, headers=headers
    )
    assert response.status_code == 404
    denials = _events(db_session, action="patient.access_denied", entity_id=patient_id)
    assert len(denials) == 2
    assert {e.event_metadata["route"] for e in denials} == {
        "/patients/{patient_id}",
        "/medication-records",
    }
    # Nothing the caller was refused was recorded as viewed.
    assert _events(db_session, action="patient.viewed", entity_id=patient_id) == []


def test_a_missing_row_is_not_recorded_as_a_denial(
    client: TestClient, db_session: Session, other_doctor: User
) -> None:
    for path in (
        f"/api/v1/patients/{uuid.uuid4()}",
        f"/api/v1/encounters/{uuid.uuid4()}",
        f"/api/v1/clinical-documents/{uuid.uuid4()}",
        f"/api/v1/patient-files/{uuid.uuid4()}",
    ):
        assert client.get(path, headers=auth_header(other_doctor)).status_code == 404

    count = db_session.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.actor_id == other_doctor.id)
    )
    assert count == 0


def test_role_denials_are_audited_against_the_target_or_the_route(
    client: TestClient,
    db_session: Session,
    admin_user: User,
    doctor_user: User,
    chart: dict[str, dict],
) -> None:
    encounter_id = chart["encounter"]["id"]
    response = client.post(
        f"/api/v1/encounters/{encounter_id}/clinical-documents",
        json={"document_type": "soap_note", "content": "Admins may not author."},
        headers=auth_header(admin_user),
    )
    assert response.status_code == 403

    event = _one(db_session, action="access.permission_denied", entity_id=encounter_id)
    assert (event.actor_id, event.entity_type, event.outcome) == (
        admin_user.id,
        "encounter",
        AuditOutcome.FAILURE,
    )
    assert event.event_metadata["error_code"] == "permission_denied"
    assert event.event_metadata["method"] == "POST"

    for path in ("/api/v1/audit-events", "/api/v1/audit-events/export"):
        assert client.get(path, headers=auth_header(doctor_user)).status_code == 403
    for route in ("/audit-events", "/audit-events/export"):
        denial = _one(
            db_session,
            action="access.permission_denied",
            entity_id=route_entity_id("GET", route),
        )
        assert (denial.actor_id, denial.entity_type) == (doctor_user.id, "api_route")
        assert denial.event_metadata["route"] == route


def test_a_failed_denial_write_keeps_the_original_404(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    other_doctor: User,
    chart: dict[str, dict],
) -> None:
    def unavailable() -> Session:
        raise ConnectionError("audit store down")

    monkeypatch.setattr(app_db_session, "SessionLocal", unavailable)

    response = client.get(
        f"/api/v1/patients/{chart['patient']['id']}", headers=auth_header(other_doctor)
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"
    assert (
        _events(db_session, action="patient.access_denied", entity_id=chart["patient"]["id"]) == []
    )


# --- export ------------------------------------------------------------------


def test_admin_exports_filtered_csv_and_the_export_is_audited_once(
    client: TestClient, db_session: Session, admin_user: User
) -> None:
    headers = auth_header(admin_user)
    patient = create_patient(client, headers)

    response = client.get(
        "/api/v1/audit-events/export",
        params={"entity_type": "patient", "entity_id": patient["id"]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="mediflow-audit-log-')
    assert disposition.endswith('.csv"')
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-audit-export-truncated"] == "false"
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [(r["action"], r["entity_id"], r["actor_id"]) for r in rows] == [
        ("patient.created", patient["id"], str(admin_user.id))
    ]

    exports = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "audit_log.exported", AuditEvent.actor_id == admin_user.id
            )
        )
    )
    assert len(exports) == 1
    metadata = dict(exports[0].event_metadata)
    metadata.pop("correlation_id")
    assert metadata == {
        "format": "csv",
        "row_count": 1,
        "truncated": False,
        "filters": ["entity_id", "entity_type"],
    }
    assert exports[0].entity_type == "audit_log"


def test_json_export_and_the_row_cap(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    admin_user: User,
) -> None:
    headers = auth_header(admin_user)
    patients = [create_patient(client, headers) for _ in range(3)]
    monkeypatch.setattr(audit_endpoints, "AUDIT_EXPORT_ROW_CAP", 2)

    response = client.get(
        "/api/v1/audit-events/export",
        params={"format": "json", "actor_id": str(admin_user.id), "entity_type": "patient"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"].endswith('.json"')
    assert response.headers["x-audit-export-truncated"] == "true"
    body = response.json()
    assert (body["row_cap"], body["total_matching"], body["truncated"]) == (2, 3, True)
    assert len(body["items"]) == 2
    assert {item["entity_id"] for item in body["items"]} <= {p["id"] for p in patients}
    # The export's own event is recorded after the read, never inside it.
    assert all(item["action"] != "audit_log.exported" for item in body["items"])


def test_export_rejects_an_unknown_format(client: TestClient, admin_user: User) -> None:
    response = client.get(
        "/api/v1/audit-events/export", params={"format": "xlsx"}, headers=auth_header(admin_user)
    )
    assert response.status_code == 422


# --- committed, not merely flushed ---------------------------------------------


@pytest.fixture
def production_client() -> Generator[TestClient, None, None]:
    """``get_db`` as production wires it: a fresh session, closed without commit."""

    def _fresh_session() -> Generator[Session, None, None]:
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _fresh_session
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.mark.usefixtures("committed_state")
def test_read_and_denial_events_survive_the_request_session(
    production_client: TestClient,
) -> None:
    admin = shared_admin()
    setup = TestingSessionLocal()
    try:
        patient = make_patient(setup, created_by_id=admin.id)
        encounter = make_encounter(
            setup, patient_id=patient.id, assigned_doctor_id=admin.id, created_by_id=admin.id
        )
    finally:
        setup.close()
    headers = auth_header(admin)

    assert (
        production_client.get(f"/api/v1/patients/{patient.id}", headers=headers).status_code == 200
    )
    denied = production_client.post(
        f"/api/v1/encounters/{encounter.id}/clinical-documents",
        json={"document_type": "soap_note", "content": "Admins may not author."},
        headers=headers,
    )
    assert denied.status_code == 403

    verify = TestingSessionLocal()
    try:
        assert len(_events(verify, action="patient.viewed", entity_id=patient.id)) == 1
        assert len(_events(verify, action="access.permission_denied", entity_id=encounter.id)) == 1
    finally:
        verify.close()


@pytest.mark.usefixtures("committed_state")
def test_record_read_commits_its_own_event() -> None:
    admin = shared_admin()
    entity_id = uuid.uuid4()
    session = TestingSessionLocal()
    try:
        AccessAuditService(session).record_read(
            actor=admin,
            action=AuditAction.PATIENT_VIEWED,
            entity_type="patient",
            entity_id=entity_id,
        )
    finally:
        session.close()  # what get_db does: no commit of its own

    verify = TestingSessionLocal()
    try:
        assert len(_events(verify, action="patient.viewed", entity_id=entity_id)) == 1
    finally:
        verify.close()
