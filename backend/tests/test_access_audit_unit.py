"""AUD-007 access audit: database-free checks of the policy machinery.

Covers the request scope, the denial middleware, metadata minimization, read
de-duplication/commit, and the CSV export renderer. Nothing here opens a
database connection: persistence is replaced by recorders or mocks. The
database-backed behaviour is in ``tests/test_access_audit.py``.
"""

from __future__ import annotations

import csv
import io
import logging
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

import app.core.access_audit as access_audit
from app.core.access_audit import (
    AccessAuditMiddleware,
    DenialEvent,
    note_access_denied,
    route_entity_id,
    safe_access_metadata,
)
from app.core.config import get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import (
    EncounterNotFoundError,
    PatientNotFoundError,
    PermissionDeniedError,
)
from app.core.middleware import correlation_id_middleware
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, AuditOutcome, UserRole
from app.models.user import User
from app.security.jwt import create_access_token
from app.services.access_audit_service import AccessAuditService
from app.services.audit_service import AUDIT_EXPORT_COLUMNS, AuditExport, audit_events_csv

ACTOR_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
_READ_SESSION = MagicMock()


def _bearer(user_id: uuid.UUID = ACTOR_ID, role: UserRole = UserRole.DOCTOR) -> dict[str, str]:
    token = create_access_token(user_id=user_id, role=role, settings=get_settings())
    return {"Authorization": f"Bearer {token}"}


def _probe_app() -> FastAPI:
    """A minimal app wired like ``app.main``: correlation outside, audit innermost.

    Every handler is a plain ``def`` so it runs in a worker thread on a copied
    context - the case the shared mutable request state exists for.
    """

    app = FastAPI()
    app.add_middleware(AccessAuditMiddleware)
    app.middleware("http")(correlation_id_middleware)
    register_exception_handlers(app)
    things = APIRouter(prefix="/things")

    @things.get("/{thing_id}/hidden")
    def hidden(thing_id: uuid.UUID) -> dict:
        note_access_denied(
            actor_id=ACTOR_ID,
            action=AuditAction.PATIENT_ACCESS_DENIED,
            entity_type="patient",
            entity_id=thing_id,
        )
        raise PatientNotFoundError()

    @things.get("/{thing_id}/missing")
    def missing(thing_id: uuid.UUID) -> dict:
        raise PatientNotFoundError()

    @things.get("/{thing_id}/caught")
    def caught(thing_id: uuid.UUID) -> dict:
        note_access_denied(
            actor_id=ACTOR_ID,
            action=AuditAction.PATIENT_ACCESS_DENIED,
            entity_type="patient",
            entity_id=thing_id,
        )
        return {"ok": True}

    @things.get("/{thing_id}/nested")
    def nested(thing_id: uuid.UUID) -> dict:
        note_access_denied(
            actor_id=ACTOR_ID,
            action=AuditAction.ENCOUNTER_ACCESS_DENIED,
            entity_type="encounter",
            entity_id=uuid.uuid4(),
        )
        note_access_denied(
            actor_id=ACTOR_ID,
            action=AuditAction.CLINICAL_DOCUMENT_ACCESS_DENIED,
            entity_type="clinical_document",
            entity_id=thing_id,
        )
        raise EncounterNotFoundError()

    @things.get("/{thing_id}/read-twice")
    def read_twice(thing_id: uuid.UUID) -> dict:
        reader = AccessAuditService(_READ_SESSION)
        actor = User(id=ACTOR_ID, role=UserRole.DOCTOR, is_active=True)
        for _ in range(2):
            reader.record_read(
                actor=actor,
                action=AuditAction.PATIENT_VIEWED,
                entity_type="patient",
                entity_id=thing_id,
            )
        return {"ok": True}

    patients = APIRouter(prefix="/patients")

    @patients.post("/{patient_id}/forbidden")
    def forbidden(patient_id: uuid.UUID) -> dict:
        raise PermissionDeniedError()

    @patients.get("")
    def directory() -> dict:
        raise PermissionDeniedError()

    app.include_router(things)
    app.include_router(patients)
    return app


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[DenialEvent]:
    events: list[DenialEvent] = []
    monkeypatch.setattr(access_audit, "persist_denial", events.append)
    return events


@pytest.fixture
def client() -> TestClient:
    return TestClient(_probe_app())


# --- denials -----------------------------------------------------------------


def test_out_of_scope_404_records_one_denial_and_keeps_the_response(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    thing_id = uuid.uuid4()
    correlation_id = str(uuid.uuid4())

    response = client.get(
        f"/things/{thing_id}/hidden", headers={"X-Correlation-ID": correlation_id}
    )

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"
    assert len(recorded) == 1
    event = recorded[0]
    assert event.actor_id == ACTOR_ID
    assert event.action == "patient.access_denied"
    assert (event.entity_type, event.entity_id) == ("patient", thing_id)
    assert event.metadata == {
        "reason": "out_of_scope",
        "http_status": 404,
        "method": "GET",
        "route": "/things/{thing_id}/hidden",
    }
    assert event.correlation_id == correlation_id


def test_a_404_for_a_missing_row_is_not_a_denial(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    assert client.get(f"/things/{uuid.uuid4()}/missing").status_code == 404
    assert recorded == []


def test_a_note_on_a_request_that_succeeds_is_discarded(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    assert client.get(f"/things/{uuid.uuid4()}/caught").status_code == 200
    assert recorded == []


def test_the_outer_note_wins_and_only_one_event_is_written(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    document_id = uuid.uuid4()

    assert client.get(f"/things/{document_id}/nested").status_code == 404

    assert [(e.action, e.entity_type, e.entity_id) for e in recorded] == [
        ("clinical_document.access_denied", "clinical_document", document_id)
    ]


def test_permission_denied_403_is_recorded_against_the_named_resource(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    patient_id = uuid.uuid4()

    response = client.post(f"/patients/{patient_id}/forbidden", headers=_bearer())

    assert response.status_code == 403
    assert len(recorded) == 1
    event = recorded[0]
    assert event.actor_id == ACTOR_ID
    assert event.action == "access.permission_denied"
    assert (event.entity_type, event.entity_id) == ("patient", patient_id)
    assert event.metadata == {
        "reason": "permission_denied",
        "http_status": 403,
        "method": "POST",
        "route": "/patients/{patient_id}/forbidden",
        "error_code": "permission_denied",
    }


def test_403_on_a_route_without_a_resource_uses_a_stable_route_entity(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    for _ in range(2):
        assert client.get("/patients", headers=_bearer()).status_code == 403

    assert [(e.entity_type, e.entity_id) for e in recorded] == [
        ("api_route", route_entity_id("GET", "/patients"))
    ] * 2


def test_403_without_a_valid_token_is_left_to_authentication(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    assert client.get("/patients").status_code == 403
    assert client.get("/patients", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 403
    assert recorded == []


def test_untrusted_correlation_ids_never_reach_the_audit_row(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    response = client.get(
        f"/things/{uuid.uuid4()}/hidden", headers={"X-Correlation-ID": "Jane Doe, DOB"}
    )

    # AUD-016: free text is replaced at the edge by a server-generated id, so the
    # row (and the response header) carries that id and never the supplied text.
    assigned = response.headers["X-Correlation-ID"]
    assert assigned != "Jane Doe, DOB"
    assert recorded[0].correlation_id == str(uuid.UUID(assigned))


def test_opaque_correlation_tokens_are_kept_like_the_mutation_audit_trail(
    client: TestClient, recorded: list[DenialEvent]
) -> None:
    # The workflow audit rows store the same token, so the events can be joined.
    client.get(f"/things/{uuid.uuid4()}/hidden", headers={"X-Correlation-ID": "phase12-security"})

    assert recorded[0].correlation_id == "phase12-security"


def test_a_failing_denial_write_never_changes_the_response(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(event: DenialEvent) -> None:
        raise RuntimeError("audit store down")

    monkeypatch.setattr(access_audit, "persist_denial", explode)

    response = client.get(f"/things/{uuid.uuid4()}/hidden")

    assert response.status_code == 404
    assert response.json()["error_code"] == "patient_not_found"


def test_persist_denial_writes_a_failure_event_in_its_own_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.db.session as db_session

    factory = MagicMock()
    session = factory.return_value.__enter__.return_value
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    entity_id = uuid.uuid4()
    correlation_id = str(uuid.uuid4())

    access_audit.persist_denial(
        DenialEvent(
            actor_id=ACTOR_ID,
            action="patient.access_denied",
            entity_type="patient",
            entity_id=entity_id,
            metadata={"reason": "out_of_scope", "http_status": 404},
            correlation_id=correlation_id,
        )
    )

    written = session.add.call_args.args[0]
    assert isinstance(written, AuditEvent)
    assert written.outcome is AuditOutcome.FAILURE
    assert (written.actor_id, written.entity_id) == (ACTOR_ID, entity_id)
    assert written.event_metadata == {
        "reason": "out_of_scope",
        "http_status": 404,
        "correlation_id": correlation_id,
    }
    session.commit.assert_called_once()


def test_persist_denial_swallows_and_logs_a_database_failure(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import app.db.session as db_session

    def unavailable() -> None:
        raise ConnectionError("database unavailable")

    monkeypatch.setattr(db_session, "SessionLocal", unavailable)

    with caplog.at_level(logging.WARNING, logger="app.core.access_audit"):
        access_audit.persist_denial(
            DenialEvent(ACTOR_ID, "patient.access_denied", "patient", uuid.uuid4(), {}, None)
        )

    assert [record.event for record in caplog.records] == ["audit.denial_write_failed"]


# --- reads -------------------------------------------------------------------


def test_a_read_is_written_and_committed_once_per_request(client: TestClient) -> None:
    _READ_SESSION.reset_mock()
    thing_id = uuid.uuid4()

    assert client.get(f"/things/{thing_id}/read-twice").status_code == 200
    assert client.get(f"/things/{thing_id}/read-twice").status_code == 200

    # One row and one commit per request, not per call.
    assert _READ_SESSION.add.call_count == 2
    assert _READ_SESSION.commit.call_count == 2
    written = _READ_SESSION.add.call_args.args[0]
    assert (written.action, written.entity_id, written.outcome) == (
        "patient.viewed",
        thing_id,
        AuditOutcome.SUCCESS,
    )


def test_a_read_with_disallowed_metadata_is_refused_before_anything_is_written() -> None:
    session = MagicMock()
    actor = User(id=ACTOR_ID, role=UserRole.ADMIN, is_active=True)

    with pytest.raises(ValueError, match="first_name"):
        AccessAuditService(session).record_read(
            actor=actor,
            action=AuditAction.PATIENT_VIEWED,
            entity_type="patient",
            entity_id=uuid.uuid4(),
            metadata={"first_name": "Jane"},
        )

    session.add.assert_not_called()
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    "metadata",
    [
        {"notes": "free text"},
        {"route": "x" * 201},
        {"filters": ["ok", {"nested": True}]},
        {"patient_id": {"id": "x"}},
    ],
)
def test_access_metadata_is_an_allow_list_of_bounded_values(metadata: dict) -> None:
    with pytest.raises(ValueError):
        safe_access_metadata(metadata)


def test_access_metadata_accepts_identifiers_counts_and_flags() -> None:
    metadata = {
        "patient_id": str(uuid.uuid4()),
        "result_count": 3,
        "truncated": False,
        "filters": ["entity_type"],
    }
    assert safe_access_metadata(metadata) == metadata


# --- export rendering ----------------------------------------------------------


def _event(**overrides: object) -> AuditEvent:
    values: dict[str, object] = {
        "id": uuid.uuid4(),
        "actor_id": ACTOR_ID,
        "action": "patient.viewed",
        "entity_type": "patient",
        "entity_id": uuid.uuid4(),
        "outcome": AuditOutcome.SUCCESS,
        "event_metadata": {"result_count": 2, "correlation_id": "c"},
        "created_at": datetime(2026, 11, 26, 9, 30, tzinfo=UTC),
    }
    values.update(overrides)
    return AuditEvent(**values)


def test_csv_export_has_a_header_and_one_compact_row_per_event() -> None:
    first, second = _event(), _event(actor_id=None, outcome=AuditOutcome.FAILURE)

    rows = list(csv.reader(io.StringIO(audit_events_csv([first, second]))))

    assert rows[0] == list(AUDIT_EXPORT_COLUMNS)
    assert rows[1] == [
        str(first.id),
        "2026-11-26T09:30:00+00:00",
        str(ACTOR_ID),
        "patient.viewed",
        "patient",
        str(first.entity_id),
        "success",
        '{"correlation_id":"c","result_count":2}',
    ]
    assert rows[2][2] == "" and rows[2][6] == "failure"
    assert len(rows) == 3


def test_csv_export_neutralizes_spreadsheet_formulas() -> None:
    rows = list(csv.reader(io.StringIO(audit_events_csv([_event(action="=HYPERLINK(1)")]))))

    assert rows[1][3] == "'=HYPERLINK(1)"


def test_export_reports_truncation_against_the_matching_total() -> None:
    events = [_event(), _event()]

    assert AuditExport(uuid.uuid4(), events, total_matching=2, row_cap=2).truncated is False
    assert AuditExport(uuid.uuid4(), events, total_matching=3, row_cap=2).truncated is True
