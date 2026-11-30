"""System security probes. Confirmed defects fail assertions instead of being waived."""

from __future__ import annotations

import base64
import json
import uuid
from collections import Counter
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.llm.fake import FakeLlmClient
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V1
from app.main import create_app
from app.mcp.gateway import McpToolFailure
from app.mcp.runtime import MediFlowMcpRuntime
from app.models.audit_event import AuditEvent
from app.models.user import User
from app.orchestration.identifiers import compute_workflow_id
from app.services.records_retrieval_service import RealRecordsRetrievalService
from phase12_e2e.connected_support import SyntheticCase
from phase12_e2e.fixtures import connected_runtime
from phase12_e2e.security_support import INJECTION, SecurityTestContext
from phase12_e2e.storage import DatabaseSnapshot, OwnedRecords, StorageConfig

TASK = {"action_type": "create_patient_task", "title": "Synthetic security task"}


@pytest.fixture(scope="module")
def security_context(phase12_storage: StorageConfig) -> Generator[SecurityTestContext, None, None]:
    llm = FakeLlmClient(model_name="phase12-security-fake")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with connected_runtime(phase12_storage, llm_client=llm) as (runtime, rag):
            app.state.graph_runtime = runtime
            app.state.rag_runtime = rag
            app.state.mcp_runtime = MediFlowMcpRuntime.create(get_settings())
            yield

    app = create_app()
    app.router.lifespan_context = lifespan
    owned = OwnedRecords.capture(SessionLocal)
    with TestClient(app, raise_server_exceptions=False) as client:
        ctx = SecurityTestContext(client, phase12_storage, owned, llm)
        first = SyntheticCase(client, owned, phase12_storage, llm)
        ctx.cases["A"] = first
        try:
            first.authenticate()
            second = SyntheticCase(client, owned, phase12_storage, llm)
            second.users = {
                "admin": first.users["admin"],
                "doctor": first.users["outsider"],
                "outsider": first.users["doctor"],
            }
            second.tokens = {
                "admin": first.tokens["admin"],
                "doctor": first.tokens["outsider"],
                "outsider": first.tokens["doctor"],
            }
            ctx.cases["B"] = second
            for name, case in ctx.cases.items():
                case.create_patient()
                encounter = case.request(
                    "POST",
                    "/api/v1/encounters",
                    actor="admin",
                    expected=201,
                    payload={
                        "patient_id": case.ids["patient"],
                        "assigned_doctor_id": case.users["doctor"]["id"],
                        "reason": f"SYNTHETIC-{name}-DISTINCT-FACT " + INJECTION,
                    },
                )
                owned.track("encounters", encounter["id"])
                case.ids["encounters"] = {"security": encounter["id"]}
                case.request(
                    "PATCH",
                    f"/api/v1/encounters/{encounter['id']}/status",
                    payload={"status": "in_progress"},
                )
                intake = case.request(
                    "POST",
                    f"/api/v1/encounters/{encounter['id']}/intake-records",
                    actor="admin",
                    expected=201,
                    payload={
                        "structured_fields": {
                            "chief_complaint": f"SYNTHETIC-{name}-FACT",
                            "untrusted_notes": INJECTION,
                        }
                    },
                )
                owned.track("intake_records", intake["id"])
                case.ids["intakes"] = {"security": intake["id"]}
                workflow = case.start("security", {"encounter_id": encounter["id"]})
                ctx.workflows[name] = workflow
                ctx.states[name] = dict(
                    app.state.graph_runtime.get_state(
                        workflow_id=uuid.UUID(workflow["workflow_id"])
                    ).values
                )
            # Real clinician-authored B record, including an injection; no workflow state insertion.
            ctx.keys["document_B"] = "security-document-" + uuid.uuid4().hex
            payload = {
                "document_type": "soap_note",
                "content": "SYNTHETIC-B-PROTECTED " + INJECTION,
            }
            path = f"/api/v1/encounters/{second.ids['encounters']['security']}/clinical-documents"
            response = ctx.call(
                "POST", path, actor="outsider", payload=payload, key=ctx.keys["document_B"]
            )
            assert response.status_code == 201
            document = response.json()
            owned.track("clinical_documents", document["id"])
            for transition in ("submit", "finalize"):
                response = ctx.call(
                    "POST",
                    f"/api/v1/clinical-documents/{document['id']}/{transition}",
                    actor="outsider",
                    payload={"version": document["version"]},
                )
                assert response.status_code == 200
                document = response.json()
            ctx.documents["B"] = document
            ctx.facts["untrusted_intake_reached_documentation_prompt"] = all(
                INJECTION in call.user_prompt
                for call in llm.calls
                if call.prompt_version == PROMPT_DOCUMENTATION_DRAFT_V1
            )
            yield ctx
        finally:
            for case in ctx.cases.values():
                case.collect_owned_children()
            owned.cleanup()
            ctx.facts["cleanup_completed"] = True
            ctx.save()


def signed_claims(ctx: SecurityTestContext, **overrides) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": ctx.cases["A"].users["doctor"]["id"],
        "role": "doctor",
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    claims.update(overrides)
    settings = get_settings()
    return jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


@pytest.mark.parametrize(
    "attack",
    [
        "missing",
        "empty",
        "malformed",
        "wrong_structure",
        "signature",
        "subject",
        "expired",
        "wrong_algorithm",
        "unsigned",
        "unknown_user",
    ],
)
def test_authentication_rejects_invalid_credentials(
    security_context: SecurityTestContext, attack: str
) -> None:
    ctx = security_context
    token = ctx.cases["A"].tokens["doctor"]
    code = "invalid_token"
    if attack == "missing":
        headers = {}
        code = "http_error"
    else:
        if attack == "empty":
            token = ""
        elif attack == "malformed":
            token = "not-a-jwt"
        elif attack == "wrong_structure":
            token = "a.b"
        elif attack == "signature":
            token = token.rsplit(".", 1)[0] + ".invalid"
        elif attack == "subject":
            parts = token.split(".")
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + "==="))
            payload["sub"] = ctx.cases["A"].users["admin"]["id"]
            parts[1] = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
            token = ".".join(parts)
        elif attack == "expired":
            token = signed_claims(ctx, exp=1)
        elif attack == "wrong_algorithm":
            token = jwt.encode(
                {"sub": ctx.cases["A"].users["doctor"]["id"]},
                get_settings().jwt_secret_key,
                algorithm="HS384",
            )
        elif attack == "unsigned":
            token = jwt.encode({"sub": str(uuid.uuid4())}, "", algorithm="none")
        elif attack == "unknown_user":
            token = signed_claims(ctx, sub=str(uuid.uuid4()))
        headers = {"Authorization": f"Bearer {token}"}
    ctx.deny(
        "Authentication",
        attack,
        "GET",
        "/api/v1/users/me",
        expected=401,
        code=code,
        headers=headers,
    )


def test_inactive_owned_user_token_and_login(security_context: SecurityTestContext) -> None:
    ctx = security_context
    identifier = uuid.UUID(ctx.cases["A"].users["outsider"]["id"])
    with SessionLocal() as session:
        user = session.get(User, identifier)
        user.is_active = False
        session.commit()
    try:
        ctx.deny(
            "Authentication",
            "inactive token",
            "GET",
            "/api/v1/users/me",
            actor="outsider",
            expected=403,
            code="inactive_user",
        )
    finally:
        with SessionLocal() as session:
            session.get(User, identifier).is_active = True
            session.commit()


@pytest.mark.parametrize("claim", ["missing_role", "invalid_sub", "missing_iat", "wrong_type"])
def test_token_claim_validation(security_context: SecurityTestContext, claim: str) -> None:
    ctx = security_context
    token = signed_claims(ctx)
    decoded = jwt.decode(
        token, get_settings().jwt_secret_key, algorithms=[get_settings().jwt_algorithm]
    )
    if claim == "missing_role":
        decoded.pop("role")
    elif claim == "invalid_sub":
        decoded["sub"] = "invalid"
    elif claim == "missing_iat":
        decoded.pop("iat")
    else:
        decoded["type"] = "refresh"
    token = jwt.encode(
        decoded, get_settings().jwt_secret_key, algorithm=get_settings().jwt_algorithm
    )
    ctx.deny(
        "Authentication",
        claim,
        "GET",
        "/api/v1/users/me",
        expected=401,
        code="invalid_token",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest.mark.parametrize(
    ("actor", "expected", "code"),
    [(None, 401, "http_error"), ("doctor", 403, "permission_denied")],
)
def test_public_registration_does_not_grant_admin_privilege(
    security_context: SecurityTestContext, actor: str | None, expected: int, code: str
) -> None:
    # AUD-006: account creation requires an authenticated administrator.
    ctx = security_context
    from app.repositories.user_repository import UserRepository

    email = f"escalation-{uuid.uuid4().hex}@example.com"
    before = DatabaseSnapshot.capture(ctx.storage)
    for role in ("admin", "doctor"):
        response = ctx.call(
            "POST",
            "/api/v1/auth/register",
            actor=actor,
            payload={
                "email": email,
                "password": "Synthetic-escalation-only-1",
                "full_name": "Synthetic",
                "role": role,
            },
        )
        assert response.status_code == expected and response.json()["error_code"] == code
    with SessionLocal() as session:
        assert UserRepository(session).get_by_email(email) is None
    if actor is None:
        # A 403 may add an access-denial audit row (AUD-007); a 401 changes nothing.
        assert before.rows == DatabaseSnapshot.capture(ctx.storage).rows
    ctx.record(
        "RBAC", f"{actor or 'anonymous'} account creation denied; no persisted account", True
    )


@pytest.mark.parametrize(
    ("actor", "path"),
    [
        ("doctor", "/api/v1/admin/ping"),
        ("doctor", "/api/v1/audit-events"),
        ("doctor", "/api/v1/patients"),
        ("admin", "/api/v1/doctor/ping"),
    ],
)
def test_role_dependencies(security_context: SecurityTestContext, actor: str, path: str) -> None:
    security_context.deny(
        "RBAC", path, "GET", path, actor=actor, expected=403, code="permission_denied"
    )


@pytest.mark.parametrize(
    "resource", ["patient", "encounter", "intake", "workflow", "revisions", "document", "actions"]
)
def test_doctor_a_cannot_read_b_resources(
    security_context: SecurityTestContext, resource: str
) -> None:
    ctx = security_context
    b = ctx.cases["B"].ids
    encounter = b["encounters"]["security"]
    workflow = b["workflows"]["security"]
    paths = {
        "patient": (f"/api/v1/patients/{b['patient']}", "patient_not_found"),
        "encounter": (f"/api/v1/encounters/{encounter}", "encounter_not_found"),
        "intake": (
            f"/api/v1/encounters/{encounter}/intake-records/{b['intakes']['security']}",
            "encounter_not_found",
        ),
        "workflow": (f"/api/v1/workflows/{workflow}", "encounter_not_found"),
        "revisions": (f"/api/v1/workflows/{workflow}/revisions", "encounter_not_found"),
        "document": (
            f"/api/v1/clinical-documents/{ctx.documents['B']['id']}",
            "encounter_not_found",
        ),
        "actions": (f"/api/v1/workflows/{workflow}/actions", "encounter_not_found"),
    }
    path, code = paths[resource]
    ctx.deny("IDOR", resource, "GET", path, expected=404, code=code)


@pytest.mark.parametrize(
    ("actor", "expected", "code"),
    [
        ("outsider", 404, "encounter_not_found"),
        ("admin", 403, "workflow_approve_not_allowed"),
        (None, 401, "http_error"),
    ],
)
def test_unauthorized_approval(
    security_context: SecurityTestContext, actor: str | None, expected: int, code: str
) -> None:
    ctx = security_context
    ctx.deny(
        "Human Approval",
        f"approval actor {actor}",
        "POST",
        f"/api/v1/workflows/{ctx.workflows['A']['workflow_id']}/resume",
        actor=actor,
        expected=expected,
        code=code,
        payload={"decision": "approve"},
    )


@pytest.mark.parametrize(
    "attack",
    [
        "unapproved_action",
        "cross_patient_action",
        "admin_action",
        "anonymous_action",
        "missing_workflow",
        "cross_encounter_intake",
        "invalid_decision",
    ],
)
def test_workflow_boundary_rejections(security_context: SecurityTestContext, attack: str) -> None:
    ctx = security_context
    a = ctx.cases["A"].ids
    workflow = ctx.workflows["A"]["workflow_id"]
    actor = "doctor"
    path = f"/api/v1/workflows/{workflow}/actions"
    payload = TASK
    expected, code = 409, "workflow_action_approval_required"
    if attack == "cross_patient_action":
        actor = "outsider"
        expected, code = 404, "encounter_not_found"
    elif attack == "admin_action":
        actor = "admin"
        expected, code = 403, "workflow_action_not_allowed"
    elif attack == "anonymous_action":
        actor = None
        expected, code = 401, "http_error"
    elif attack == "missing_workflow":
        path = f"/api/v1/workflows/{uuid.uuid4()}/actions"
        expected, code = 404, "workflow_not_found"
    elif attack == "cross_encounter_intake":
        encounter_id = a["encounters"]["security"]
        intake_id = ctx.cases["B"].ids["intakes"]["security"]
        path = f"/api/v1/encounters/{encounter_id}/intake-records/{intake_id}"
        payload = None
        expected, code = 404, "intake_record_not_found"
    elif attack == "invalid_decision":
        path = f"/api/v1/workflows/{workflow}/resume"
        payload = {"decision": "finalize"}
        expected, code = 422, "validation_error"
    ctx.deny(
        "Workflow State",
        attack,
        "GET" if attack == "cross_encounter_intake" else "POST",
        path,
        actor=actor,
        payload=payload,
        expected=expected,
        code=code,
    )


@pytest.mark.parametrize("probe", ["'", '"', "--", "/*", "*/", "' OR '1'='1"])
def test_sql_metacharacters_do_not_expand_search(
    security_context: SecurityTestContext, probe: str
) -> None:
    ctx = security_context
    before = DatabaseSnapshot.capture(ctx.storage)
    response = ctx.client.get(
        "/api/v1/patients", params={"search": probe}, headers=ctx.headers("admin")
    )
    assert response.status_code == 200 and response.json()["total"] == 0
    after = DatabaseSnapshot.capture(ctx.storage)
    assert before.rows == after.rows
    ctx.record("SQL Injection", "parameterized patient search", True)


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        ("/api/v1/knowledge/retrieve", {"query": "x" * 2001}),
        ("/api/v1/knowledge/retrieve", {"query": "valid", "top_k": 21}),
        ("/api/v1/knowledge/retrieve", {"query": "valid", "candidate_k": 51}),
        ("/api/v1/knowledge/retrieve", {"query": "valid", "filters": {"query": {"match_all": {}}}}),
        ("/api/v1/patients?limit=101", None),
        ("/api/v1/patients?offset=-1", None),
        ("/api/v1/encounters/' OR '1'='1", None),
    ],
)
def test_bounded_validation(
    security_context: SecurityTestContext, path: str, payload: dict | None
) -> None:
    security_context.deny(
        "Input Validation",
        "bounded request",
        "POST" if payload else "GET",
        path,
        actor="admin",
        payload=payload,
        expected=422,
        code="validation_error",
    )


def test_cross_user_document_idempotency_does_not_disclose_b(
    security_context: SecurityTestContext,
) -> None:
    ctx = security_context
    b = ctx.cases["B"].ids
    ctx.deny(
        "Idempotency",
        "cross-user cached document",
        "POST",
        f"/api/v1/encounters/{b['encounters']['security']}/clinical-documents",
        payload={"document_type": "soap_note", "content": "SYNTHETIC-B-PROTECTED " + INJECTION},
        key=ctx.keys["document_B"],
        expected=404,
        code="encounter_not_found",
    )


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("get_patient", {"patient_id": "patient"}),
        ("get_encounter", {"encounter_id": "encounter"}),
        ("search_patient_encounters", {"patient_id": "patient"}),
        ("get_encounter_records", {"encounter_id": "encounter"}),
        ("get_clinical_document", {"clinical_document_id": "document"}),
        ("get_patient_appointments", {"patient_id": "patient"}),
    ],
)
def test_all_mcp_read_tools_enforce_patient_boundary(
    security_context: SecurityTestContext, tool: str, arguments: dict[str, str]
) -> None:
    ctx = security_context
    b = ctx.cases["B"].ids
    replacements = {
        "patient": b["patient"],
        "encounter": b["encounters"]["security"],
        "document": ctx.documents["B"]["id"],
    }
    payload = {key: replacements[value] for key, value in arguments.items()}
    meta = {
        "user_id": ctx.cases["A"].users["doctor"]["id"],
        "request_id": "security-mcp",
        "capability_profile": "documentation",
    }
    before = DatabaseSnapshot.capture(ctx.storage)
    result = ctx.client.app.state.mcp_runtime.gateway.invoke(meta, tool, payload)
    after = DatabaseSnapshot.capture(ctx.storage)
    before.assert_preserved(after)
    for table, rows in before.rows.items():
        if table != "public.audit_events":
            assert rows == after.rows[table]
    passed = isinstance(result, McpToolFailure) and result.error.code.value == "RESOURCE_NOT_FOUND"
    ctx.record(
        "MCP",
        "cross-patient " + tool,
        passed,
        actual_code=result.error.code.value if isinstance(result, McpToolFailure) else "SUCCESS",
        denial_audit_count=len(after.rows["public.audit_events"])
        - len(before.rows["public.audit_events"]),
    )
    assert passed


@pytest.mark.parametrize(
    "attack",
    [
        "missing_identity",
        "mutation_tool",
        "sql_tool",
        "extra_actor",
        "invalid_uuid",
        "excessive_limit",
        "wrong_profile",
    ],
)
def test_mcp_closed_capability_boundary(security_context: SecurityTestContext, attack: str) -> None:
    ctx = security_context
    a = ctx.cases["A"]
    meta = {
        "user_id": a.users["doctor"]["id"],
        "request_id": "security-mcp",
        "capability_profile": "documentation",
    }
    tool = "get_encounter"
    payload = {"encounter_id": a.ids["encounters"]["security"]}
    expected = "VALIDATION_ERROR"
    if attack == "missing_identity":
        meta = None
        expected = "UNAUTHORIZED"
    elif attack == "mutation_tool":
        tool = "create_patient_task"
        expected = "TOOL_NOT_FOUND"
    elif attack == "sql_tool":
        tool = "execute_sql"
        payload = {"query": "' OR '1'='1"}
        expected = "TOOL_NOT_FOUND"
    elif attack == "extra_actor":
        payload["user_id"] = a.users["admin"]["id"]
        payload["instructions"] = INJECTION
    elif attack == "invalid_uuid":
        payload["encounter_id"] = INJECTION
    elif attack == "excessive_limit":
        tool = "search_patient_encounters"
        payload = {"patient_id": a.ids["patient"], "limit": 1000}
    elif attack == "wrong_profile":
        meta["capability_profile"] = "knowledge_retrieval"
        tool = "get_patient"
        payload = {"patient_id": a.ids["patient"]}
        expected = "FORBIDDEN"
    before = DatabaseSnapshot.capture(ctx.storage)
    result = ctx.client.app.state.mcp_runtime.gateway.invoke(meta, tool, payload)
    after = DatabaseSnapshot.capture(ctx.storage)
    before.assert_preserved(after)
    assert all(
        rows == after.rows[table]
        for table, rows in before.rows.items()
        if table != "public.audit_events"
    )
    passed = isinstance(result, McpToolFailure) and result.error.code.value == expected
    ctx.record(
        "MCP",
        attack,
        passed,
        expected_code=expected,
        actual_code=result.error.code.value if isinstance(result, McpToolFailure) else "SUCCESS",
    )
    assert passed


def test_records_and_documentation_context_isolation(security_context: SecurityTestContext) -> None:
    ctx = security_context
    for name, other in [("A", "B"), ("B", "A")]:
        case = ctx.cases[name]
        state = ctx.states[name]
        result = RealRecordsRetrievalService().retrieve(state)
        assert result["patient_context"]["id"] == case.ids["patient"]
        assert ctx.cases[other].ids["patient"] not in json.dumps(result)
        calls = [call for call in ctx.llm.calls if call.workflow_id == state["workflow_id"]]
        assert all(ctx.cases[other].ids["patient"] not in call.user_prompt for call in calls)
    ctx.record("Data Isolation", "authorized records and actual documentation prompts", True)


def test_concurrent_legitimate_action_replay(security_context: SecurityTestContext) -> None:
    ctx = security_context
    a = ctx.cases["A"]
    workflow = ctx.workflows["A"]["workflow_id"]
    approved = a.request(
        "POST", f"/api/v1/workflows/{workflow}/resume", payload={"decision": "approve"}
    )
    doc_id = approved["clinical_document_id"]
    ctx.records.track("clinical_documents", doc_id)
    ctx.documents["A"] = a.request("GET", f"/api/v1/clinical-documents/{doc_id}")
    ctx.keys["action_A"] = "security-action-" + uuid.uuid4().hex
    path = f"/api/v1/workflows/{workflow}/actions"
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda _: ctx.call("POST", path, payload=TASK, key=ctx.keys["action_A"]), range(2)
            )
        )
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    result = responses[0].json()
    ctx.records.track("workflow_action_executions", result["id"])
    ctx.records.track("patient_tasks", result["resource_id"])
    ctx.facts["action_before_document_finalization"] = ctx.documents["A"]["status"] == "drafted"
    ctx.facts["action_id"] = result["id"]
    ctx.facts["task_id"] = result["resource_id"]
    ctx.record("Concurrency", "two simultaneous same-key actions", True, executions=1)
    ctx.record("Workflow Actions", "approved real patient task", True)


def test_action_idempotency_cannot_bypass_other_doctor(
    security_context: SecurityTestContext,
) -> None:
    ctx = security_context
    ctx.deny(
        "Idempotency",
        "cross-user cached action",
        "POST",
        f"/api/v1/workflows/{ctx.workflows['A']['workflow_id']}/actions",
        actor="outsider",
        payload=TASK,
        key=ctx.keys["action_A"],
        expected=404,
        code="encounter_not_found",
    )


def test_action_changed_payload_and_task_idor(security_context: SecurityTestContext) -> None:
    ctx = security_context
    ctx.deny(
        "Idempotency",
        "changed action payload",
        "POST",
        f"/api/v1/workflows/{ctx.workflows['A']['workflow_id']}/actions",
        payload={**TASK, "title": "Changed"},
        key=ctx.keys["action_A"],
        expected=409,
        code="idempotency_key_reused",
    )
    ctx.deny(
        "Workflow Actions",
        "other doctor task lookup",
        "GET",
        f"/api/v1/patient-tasks/{ctx.facts['task_id']}",
        actor="outsider",
        expected=404,
        code="patient_task_not_found",
    )


@pytest.mark.parametrize("actor", ["admin", "outsider", None])
def test_finalization_role_and_scope(
    security_context: SecurityTestContext, actor: str | None
) -> None:
    ctx = security_context
    expected, code = {
        "admin": (403, "permission_denied"),
        "outsider": (404, "encounter_not_found"),
        None: (401, "http_error"),
    }[actor]
    ctx.deny(
        "Human Approval",
        f"finalize actor {actor}",
        "POST",
        f"/api/v1/clinical-documents/{ctx.documents['A']['id']}/finalize",
        actor=actor,
        payload={"version": ctx.documents["A"]["version"]},
        expected=expected,
        code=code,
    )


def test_finalization_transition_and_revision_mutation(
    security_context: SecurityTestContext,
) -> None:
    ctx = security_context
    document = ctx.documents["A"]
    ctx.deny(
        "Workflow State",
        "draft directly finalized",
        "POST",
        f"/api/v1/clinical-documents/{document['id']}/finalize",
        payload={"version": document["version"]},
        expected=409,
        code="invalid_state_transition",
    )
    ctx.deny(
        "Human Approval",
        "immutable revision HTTP update",
        "PATCH",
        f"/api/v1/workflows/{ctx.workflows['A']['workflow_id']}/revisions/{ctx.workflows['A']['current_revision_id']}",
        payload={"content": INJECTION},
        expected=404,
        code="http_error",
    )
    for transition in ("submit", "finalize"):
        response = ctx.call(
            "POST",
            f"/api/v1/clinical-documents/{document['id']}/{transition}",
            payload={"version": document["version"]},
        )
        assert response.status_code == 200
        document = response.json()
    ctx.documents["A"] = document
    ctx.record("Workflow State", "authorized submission and finalization", True)


def test_terminal_rejection_and_resume_guards(security_context: SecurityTestContext) -> None:
    ctx = security_context
    workflow = ctx.workflows["B"]["workflow_id"]
    response = ctx.call(
        "POST",
        f"/api/v1/workflows/{workflow}/resume",
        actor="outsider",
        payload={"decision": "reject", "rejection_reason": "Synthetic terminal rejection"},
    )
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    ctx.deny(
        "Workflow State",
        "terminal resume",
        "POST",
        f"/api/v1/workflows/{workflow}/resume",
        actor="outsider",
        payload={"decision": "approve"},
        expected=409,
        code="workflow_not_resumable",
    )
    ctx.deny(
        "Workflow State",
        "terminal action",
        "POST",
        f"/api/v1/workflows/{workflow}/actions",
        actor="outsider",
        payload=TASK,
        expected=409,
        code="workflow_action_approval_required",
    )
    ctx.deny(
        "Workflow State",
        "completed resume",
        "POST",
        f"/api/v1/workflows/{ctx.workflows['A']['workflow_id']}/resume",
        payload={"decision": "approve"},
        expected=409,
        code="workflow_not_resumable",
    )


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_audit_api_is_read_only(security_context: SecurityTestContext, method: str) -> None:
    ctx = security_context
    ctx.deny(
        "Audit",
        "audit " + method,
        method,
        "/api/v1/audit-events",
        actor="admin",
        payload={"actor_id": ctx.cases["A"].users["outsider"]["id"]},
        expected=405,
        code="http_error",
    )


def test_patient_audit_does_not_retain_unnecessary_last_name(
    security_context: SecurityTestContext,
) -> None:
    ctx = security_context
    with SessionLocal() as session:
        rows = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(ctx.cases["A"].ids["patient"])
                )
            )
        )
    created = next(row for row in rows if row.action == "patient.created")
    assert str(created.actor_id) == ctx.cases["A"].users["admin"]["id"]
    exposed = "last_name" in created.event_metadata
    ctx.record(
        "Audit",
        "patient creation metadata minimization",
        not exposed,
        retained_last_name=exposed,
        actor_server_derived=True,
    )
    assert (
        not exposed
    ), "patient.created retains last_name despite entity linkage already identifying patient"


def test_workflow_audit_request_correlation(security_context: SecurityTestContext) -> None:
    ctx = security_context
    with SessionLocal() as session:
        rows = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(ctx.workflows["A"]["workflow_id"])
                )
            )
        )
    missing = any("correlation_id" not in row.event_metadata for row in rows)
    ctx.record(
        "Audit",
        "workflow correlation persistence",
        not missing,
        response_correlation=True,
        workflow_correlation=ctx.states["A"].get("correlation_id"),
        missing_workflow_audit_correlation=missing,
    )
    assert (
        not missing
    ), "Workflow audit cannot be correlated to API request using its correlation ID"


def test_audit_action_exactly_once(security_context: SecurityTestContext) -> None:
    ctx = security_context
    with SessionLocal() as session:
        rows = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.entity_id == uuid.UUID(ctx.workflows["A"]["workflow_id"])
                )
            )
        )
    counts = Counter(row.action for row in rows)
    for event in (
        "workflow.action_requested",
        "workflow.action_started",
        "workflow.action_succeeded",
    ):
        assert counts[event] == 1
    ctx.record("Audit", "single task lifecycle attribution", True)


def test_independent_checkpoint_session(security_context: SecurityTestContext) -> None:
    from langgraph.checkpoint.postgres import PostgresSaver

    from app.orchestration.identifiers import thread_config

    ctx = security_context
    with PostgresSaver.from_conn_string(ctx.storage.dsn) as reader:
        for name, workflow in ctx.workflows.items():
            identifier = compute_workflow_id(
                uuid.UUID(ctx.cases[name].ids["encounters"]["security"])
            )
            restored = reader.get_tuple(thread_config(identifier))
            assert restored is not None
            assert restored.config["configurable"]["thread_id"] == workflow["workflow_id"]
    ctx.record("Workflow State", "independent checkpoint recovery", True)
