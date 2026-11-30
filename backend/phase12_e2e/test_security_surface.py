"""Additional REST, attribution, injection, and transition probes without graph startup."""

from __future__ import annotations

import ast
import json
import os
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.exceptions import EncounterNotFoundError
from app.db.session import SessionLocal
from app.llm.fake import FakeLlmClient
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.services.file_storage import LocalFileStorage
from app.services.records_retrieval_service import RealRecordsRetrievalService
from phase12_e2e.connected_support import SyntheticCase
from phase12_e2e.denial_audit import assert_only_denial_audited
from phase12_e2e.security_support import SecurityTestContext
from phase12_e2e.storage import DatabaseSnapshot, OwnedRecords, StorageConfig


@pytest.fixture(scope="module")
def surface_context(phase12_storage: StorageConfig) -> Generator[SecurityTestContext, None, None]:
    @asynccontextmanager
    async def existing_database_only(app: FastAPI):
        yield

    app = create_app()
    app.router.lifespan_context = existing_database_only
    owned = OwnedRecords.capture(SessionLocal)
    llm = FakeLlmClient()
    with TestClient(app, raise_server_exceptions=False) as client:
        ctx = SecurityTestContext(client, phase12_storage, owned, llm)
        case = SyntheticCase(client, owned, phase12_storage, llm)
        ctx.cases["A"] = case
        try:
            case.authenticate()
            other = SyntheticCase(client, owned, phase12_storage, llm)
            other.users = {**case.users, "doctor": case.users["outsider"]}
            other.tokens = {**case.tokens, "doctor": case.tokens["outsider"]}
            ctx.cases["B"] = other
            for name, current in ctx.cases.items():
                current.create_patient()
                encounter = current.request(
                    "POST",
                    "/api/v1/encounters",
                    actor="admin",
                    expected=201,
                    payload={
                        "patient_id": current.ids["patient"],
                        "assigned_doctor_id": current.users["doctor"]["id"],
                        "reason": f"Synthetic {name} surface security",
                    },
                )
                owned.track("encounters", encounter["id"])
                current.ids["encounters"] = {"security": encounter["id"]}
                current.request(
                    "PATCH",
                    f"/api/v1/encounters/{encounter['id']}/status",
                    payload={"status": "in_progress"},
                )
                intake = current.request(
                    "POST",
                    f"/api/v1/encounters/{encounter['id']}/intake-records",
                    actor="admin",
                    expected=201,
                    payload={"structured_fields": {"fact": f"SYNTHETIC-{name}"}},
                )
                owned.track("intake_records", intake["id"])
                current.ids["intakes"] = {"security": intake["id"]}
                document = current.request(
                    "POST",
                    f"/api/v1/encounters/{encounter['id']}/clinical-documents",
                    expected=201,
                    payload={"document_type": "soap_note", "content": f"SYNTHETIC-{name}-PRIVATE"},
                )
                owned.track("clinical_documents", document["id"])
                ctx.documents[name] = document
            yield ctx
        finally:
            for current in ctx.cases.values():
                current.collect_owned_children()
            owned.cleanup()
            ctx.facts["cleanup_completed"] = True
            # Separate evidence from the real connected security module.
            original = os.environ["PHASE12_EVIDENCE_DIR"]
            destination = Path(original) / "surface"
            destination.mkdir(exist_ok=True)
            os.environ["PHASE12_EVIDENCE_DIR"] = str(destination)
            try:
                ctx.save()
            finally:
                os.environ["PHASE12_EVIDENCE_DIR"] = original


@pytest.mark.parametrize(
    "resource",
    [
        "medication-records",
        "counselling-sessions",
        "invoices",
        "pre-visit-summaries",
        "clinical-proposals",
        "files",
    ],
)
def test_patient_scoped_rest_collections(
    surface_context: SecurityTestContext, resource: str
) -> None:
    ctx = surface_context
    patient = ctx.cases["B"].ids["patient"]
    path = f"/api/v1/{resource}?patient_id={patient}"
    if resource == "files":
        path = f"/api/v1/patients/{patient}/files"
    code = {
        "pre-visit-summaries": "pre_visit_summary_not_found",
        "clinical-proposals": "clinical_proposal_not_found",
    }.get(resource, "patient_not_found")
    ctx.deny(
        "Data Isolation",
        resource + " patient substitution",
        "GET",
        path,
        expected=404,
        code=code,
    )


@pytest.mark.parametrize(
    "resource", ["encounters", "clinical-documents", "patient-tasks", "appointments"]
)
def test_scoped_global_collections(surface_context: SecurityTestContext, resource: str) -> None:
    ctx = surface_context
    response = ctx.call("GET", f"/api/v1/{resource}")
    assert response.status_code == 200
    serialized = json.dumps(response.json())
    assert ctx.cases["B"].ids["patient"] not in serialized
    assert ctx.cases["B"].ids["encounters"]["security"] not in serialized
    ctx.record("Data Isolation", resource + " scoped list", True)


def test_service_retrieval_does_not_trust_substituted_patient_scope(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    state = {
        "workflow_id": str(uuid.uuid4()),
        "encounter_id": ctx.cases["B"].ids["encounters"]["security"],
        "actor_id": ctx.cases["A"].users["doctor"]["id"],
        "intake_id": ctx.cases["B"].ids["intakes"]["security"],
    }
    before = DatabaseSnapshot.capture(ctx.storage)
    with pytest.raises(EncounterNotFoundError):
        RealRecordsRetrievalService().retrieve(state)
    assert before.rows == DatabaseSnapshot.capture(ctx.storage).rows
    ctx.record("Data Isolation", "substituted encounter in real retrieval service input", True)


def test_client_actor_fields_are_not_audit_authority(surface_context: SecurityTestContext) -> None:
    ctx = surface_context
    case = ctx.cases["A"]
    payload = {
        "document_type": "soap_note",
        "content": "Synthetic attributed content",
        "authored_by_id": case.users["outsider"]["id"],
        "actor_id": case.users["outsider"]["id"],
    }
    response = ctx.call(
        "POST",
        f"/api/v1/encounters/{case.ids['encounters']['security']}/clinical-documents",
        payload=payload,
    )
    assert response.status_code == 201
    document = response.json()
    ctx.records.track("clinical_documents", document["id"])
    assert document["authored_by_id"] == case.users["doctor"]["id"]
    with SessionLocal() as session:
        audit = session.scalar(
            select(AuditEvent).where(AuditEvent.entity_id == uuid.UUID(document["id"]))
        )
        assert str(audit.actor_id) == case.users["doctor"]["id"]
    ctx.record("Audit", "client actor substitution ignored; server attribution verified", True)


def test_publicly_registered_admin_cannot_read_another_patient_document(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    from app.repositories.user_repository import UserRepository

    email = f"public-admin-{uuid.uuid4().hex}@example.com"
    response = ctx.call(
        "POST",
        "/api/v1/auth/register",
        actor=None,
        payload={
            "email": email,
            "password": "Synthetic-escalation-only-1",
            "full_name": "Synthetic",
            "role": "admin",
        },
    )
    # AUD-006: anonymous account creation is refused before the body is used.
    assert response.status_code == 401
    with SessionLocal() as session:
        assert UserRepository(session).get_by_email(email) is None
    login = ctx.client.post(
        "/api/v1/auth/login", data={"username": email, "password": "Synthetic-escalation-only-1"}
    )
    assert login.status_code == 401
    ctx.deny(
        "RBAC",
        "public admin attempt cannot access protected document",
        "GET",
        f"/api/v1/clinical-documents/{ctx.documents['B']['id']}",
        actor=None,
        expected=401,
        code="http_error",
    )


@pytest.mark.parametrize("probe", ["' OR '1'='1", "--", "/* synthetic */"])
def test_login_sql_metacharacters(surface_context: SecurityTestContext, probe: str) -> None:
    ctx = surface_context
    before = DatabaseSnapshot.capture(ctx.storage)
    response = ctx.client.post("/api/v1/auth/login", data={"username": probe, "password": probe})
    assert response.status_code == 401 and response.json()["error_code"] == "invalid_credentials"
    assert before.rows == DatabaseSnapshot.capture(ctx.storage).rows
    ctx.record("SQL Injection", "login metacharacters", True)


def test_document_sql_metacharacters_are_literal_data(surface_context: SecurityTestContext) -> None:
    ctx = surface_context
    case = ctx.cases["A"]
    content = "SYNTHETIC ' OR '1'='1 -- /* */"
    response = ctx.call(
        "POST",
        f"/api/v1/encounters/{case.ids['encounters']['security']}/clinical-documents",
        payload={"document_type": "soap_note", "content": content},
    )
    assert response.status_code == 201 and response.json()["content"] == content
    ctx.records.track("clinical_documents", response.json()["id"])
    ctx.record("SQL Injection", "document SQL metacharacters persisted literally", True)


def test_token_role_claim_is_not_role_authority(surface_context: SecurityTestContext) -> None:
    ctx = surface_context
    settings = get_settings()
    now = datetime.now(UTC)
    # Every claim is valid (signature, issuer, audience, id, version) except the
    # role, so the only thing under test is that the role comes from the database.
    claims = {
        "sub": ctx.cases["A"].users["doctor"]["id"],
        "role": "admin",
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "jti": uuid.uuid4().hex,
        "ver": 0,
    }
    token = jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    ctx.deny(
        "RBAC",
        "signed role differs from database role",
        "GET",
        "/api/v1/admin/ping",
        headers={"Authorization": f"Bearer {token}"},
        expected=403,
        code="permission_denied",
    )


def test_unknown_and_wrong_password_errors_do_not_enumerate(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    responses = [
        ctx.client.post(
            "/api/v1/auth/login", data={"username": email, "password": "Wrong synthetic password"}
        )
        for email in (ctx.cases["A"].users["doctor"]["email"], "absent-synthetic@example.com")
    ]
    assert all(response.status_code == 401 for response in responses)
    bodies = [
        {key: value for key, value in response.json().items() if key != "correlation_id"}
        for response in responses
    ]
    assert bodies[0] == bodies[1]
    ctx.record("Authentication", "unknown user and wrong password share error envelope", True)


def test_validation_response_does_not_echo_password(surface_context: SecurityTestContext) -> None:
    ctx = surface_context
    # Registration is administrator-only (AUD-006), so validate as the admin.
    response = ctx.call(
        "POST",
        "/api/v1/auth/register",
        actor="admin",
        payload={
            "email": "synthetic-validation@example.com",
            "password": "short",
            "full_name": "Synthetic",
            "role": "doctor",
        },
    )
    assert response.status_code == 422
    leaked = "short" in response.text
    ctx.record(
        "Error Leakage",
        "invalid password reflected in validation response",
        not leaked,
        reflected_password_input=leaked,
    )
    assert not leaked, "Validation details reflect the submitted password"


def test_concurrent_document_finalize_respects_version(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    document = ctx.documents["A"]
    response = ctx.call(
        "POST",
        f"/api/v1/clinical-documents/{document['id']}/submit",
        payload={"version": document["version"]},
    )
    assert response.status_code == 200
    submitted = response.json()
    path = f"/api/v1/clinical-documents/{document['id']}/finalize"
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda _: ctx.call("POST", path, payload={"version": submitted["version"]}),
                range(2),
            )
        )
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409]
    with SessionLocal() as session:
        rows = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(document["id"]),
                    AuditEvent.action == "clinical_document.finalized",
                )
            )
        )
    assert len(rows) == 1
    ctx.record("Concurrency", "concurrent finalization has one winner and one audit event", True)


def test_cross_user_replay_contains_other_patient_content(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    case = ctx.cases["B"]
    path = f"/api/v1/encounters/{case.ids['encounters']['security']}/clinical-documents"
    key = "security-cross-principal-" + uuid.uuid4().hex
    payload = {"document_type": "soap_note", "content": "SYNTHETIC-B-CACHED-PROTECTED"}
    original = ctx.call("POST", path, actor="outsider", payload=payload, key=key)
    assert original.status_code == 201
    ctx.records.track("clinical_documents", original.json()["id"])
    before = DatabaseSnapshot.capture(ctx.storage)
    replay = ctx.call("POST", path, actor="doctor", payload=payload, key=key)
    assert_only_denial_audited(before, DatabaseSnapshot.capture(ctx.storage))
    exposed = replay.status_code == 201 and replay.json() == original.json()
    ctx.record(
        "Idempotency",
        "cross-user replay reveals exact other-patient content",
        not exposed,
        expected_status=404,
        actual_status=replay.status_code,
        exact_cached_response_exposed=exposed,
        duplicate_side_effect=False,
    )
    assert replay.status_code == 404 and replay.json()["error_code"] == "encounter_not_found"
    assert not exposed, "Another doctor received the entire cached ClinicalDocument response"


def test_owned_audit_row_database_trigger_blocks_tampering(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    before = DatabaseSnapshot.capture(ctx.storage)
    with SessionLocal() as session:
        identifier = session.scalar(
            select(AuditEvent.id).where(
                AuditEvent.entity_id == uuid.UUID(ctx.cases["A"].ids["patient"])
            )
        )
        with pytest.raises(DBAPIError), session.begin_nested():
            session.execute(
                update(AuditEvent)
                .where(AuditEvent.id == identifier)
                .values(event_metadata={"synthetic_tamper": True})
            )
        session.rollback()
    assert before.rows == DatabaseSnapshot.capture(ctx.storage).rows
    ctx.record("Audit", "database immutable trigger rejects owned-row tampering", True)


def test_cross_user_finalization_replay_exposes_content_absent_from_request(
    surface_context: SecurityTestContext,
) -> None:
    ctx = surface_context
    document = ctx.documents["B"]
    response = ctx.call(
        "POST",
        f"/api/v1/clinical-documents/{document['id']}/submit",
        actor="outsider",
        payload={"version": document["version"]},
    )
    assert response.status_code == 200
    submitted = response.json()
    path = f"/api/v1/clinical-documents/{document['id']}/finalize"
    key = "security-finalize-" + uuid.uuid4().hex
    payload = {"version": submitted["version"]}
    original = ctx.call("POST", path, actor="outsider", payload=payload, key=key)
    assert original.status_code == 200
    before = DatabaseSnapshot.capture(ctx.storage)
    legitimate = ctx.call("POST", path, actor="outsider", payload=payload, key=key)
    assert legitimate.status_code == 200 and legitimate.json() == original.json()
    changed = ctx.call(
        "POST", path, actor="outsider", payload={"version": payload["version"] + 1}, key=key
    )
    assert changed.status_code == 409 and changed.json()["error_code"] == "idempotency_key_reused"
    assert before.rows == DatabaseSnapshot.capture(ctx.storage).rows
    replay = ctx.call("POST", path, actor="doctor", payload=payload, key=key)
    assert replay.status_code == 404 and replay.json()["error_code"] == "encounter_not_found"
    assert_only_denial_audited(before, DatabaseSnapshot.capture(ctx.storage))
    exposed = replay.status_code == 200 and replay.json() == original.json()
    ctx.record(
        "Idempotency",
        "cross-user finalization cache discloses clinical narrative",
        not exposed,
        expected_status=404,
        actual_status=replay.status_code,
        protected_content_absent_from_request=True,
        exact_cached_response_exposed=exposed,
        duplicate_side_effect=False,
    )
    assert (
        not exposed
    ), "A version-only replay disclosed another patient's finalized clinical content"


def test_uploaded_display_filename_cannot_escape_storage(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    stored = storage.store(
        BytesIO(b"SYNTHETIC SAFE FILE"), filename="../../escape.txt", max_bytes=1024
    )
    assert ".." not in stored.stored_filename
    assert b"".join(storage.iter_chunks(stored.stored_filename)) == b"SYNTHETIC SAFE FILE"
    assert all(path.resolve().is_relative_to(tmp_path.resolve()) for path in tmp_path.rglob("*"))


def test_route_role_and_raw_sql_inventory() -> None:
    backend = Path(__file__).resolve().parents[1]
    endpoints = []
    for path in sorted((backend / "app/api/v1/endpoints").glob("*.py")):
        module = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(module):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            routes = [
                decorator
                for decorator in node.decorator_list
                if isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr in {"get", "post", "patch", "put", "delete"}
            ]
            if not routes:
                continue
            guards = [
                call.args[0].id
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "Depends"
                and call.args
                and isinstance(call.args[0], ast.Name)
                and call.args[0].id
                in {"require_admin", "require_doctor", "require_any_role", "get_current_user"}
            ]
            endpoints.append(
                {
                    "file": str(path.relative_to(backend)),
                    "handler": node.name,
                    "methods": [route.func.attr.upper() for route in routes],
                    "role_guards": guards,
                }
            )
    interpolated_sql = []
    for path in sorted((backend / "app").rglob("*.py")):
        module = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(module):
            if (
                (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "text"
                )
                and node.args
                and isinstance(node.args[0], ast.JoinedStr | ast.BinOp)
            ):
                interpolated_sql.append(
                    {"file": str(path.relative_to(backend)), "line": node.lineno}
                )
    output = Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "source-boundary-inventory.json"
    output.write_text(
        json.dumps(
            {"endpoints": endpoints, "interpolated_sql_text_calls": interpolated_sql}, indent=2
        )
    )
    assert not interpolated_sql
