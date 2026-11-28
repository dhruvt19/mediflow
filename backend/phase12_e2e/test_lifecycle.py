"""Storage/lifecycle probes only; no clinical workflow or LLM execution."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import TypedDict

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from app.orchestration.identifiers import compute_workflow_id, thread_config
from phase12_e2e.storage import DatabaseSnapshot, OwnedRecords, StorageConfig


class ProbeState(TypedDict):
    marker: str
    persisted: bool


def persist_marker(state: ProbeState) -> dict[str, bool]:
    """One nonclinical node; LangGraph itself produces all checkpoint state."""
    return {"persisted": True}


def test_actual_checkpoint_persists_across_closed_connections(
    phase12_storage: StorageConfig,
) -> None:
    before = DatabaseSnapshot.capture(phase12_storage)
    identifier = compute_workflow_id(uuid.uuid4())
    config = thread_config(identifier)
    builder = StateGraph(ProbeState)
    builder.add_node("persist_marker", persist_marker)
    builder.add_edge(START, "persist_marker")
    builder.add_edge("persist_marker", END)
    with PostgresSaver.from_conn_string(phase12_storage.dsn) as writer:
        writer_pid = writer.conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
        graph = builder.compile(checkpointer=writer)
        assert graph.invoke({"marker": str(identifier), "persisted": False}, config)["persisted"]
        original = graph.get_state(config)
        assert original.next == ()
    # Writer connection is closed BEFORE a wholly separate saver/session opens.
    with PostgresSaver.from_conn_string(phase12_storage.dsn) as reader:
        reader_pid = reader.conn.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"]
        assert reader_pid != writer_pid
        restored = builder.compile(checkpointer=reader).get_state(config)
        assert restored.values == original.values == {"marker": str(identifier), "persisted": True}
        assert restored.config["configurable"]["thread_id"] == str(identifier)
        assert (
            restored.config["configurable"]["checkpoint_id"]
            == original.config["configurable"]["checkpoint_id"]
        )
        checkpoint = reader.get_tuple(config)
        assert checkpoint is not None
        assert checkpoint.config["configurable"]["thread_id"] == str(identifier)
    (Path(os.environ["PHASE12_EVIDENCE_DIR"]) / "checkpoint-probe.json").write_text(
        json.dumps(
            {
                "thread_id": str(identifier),
                "writer_backend_pid": writer_pid,
                "reader_backend_pid": reader_pid,
                "writer_closed_before_read": True,
                "checkpoint_id": restored.config["configurable"]["checkpoint_id"],
                "values_recovered": restored.values == original.values,
                "checkpoint_schema": phase12_storage.checkpoint_schema,
            },
            indent=2,
        )
    )
    before.assert_preserved(DatabaseSnapshot.capture(phase12_storage))


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://unused@127.0.0.1:5432/mediflow_test",
        "postgresql+psycopg://unused@127.0.0.1:5543/mediflow",
        "postgresql+psycopg://unused@localhost:5543/mediflow_test",
    ],
)
def test_database_guard_rejects_other_targets_without_connecting(url: str) -> None:
    with pytest.raises(ValueError, match="Only"):
        StorageConfig(url, "phase12_contract_full")


def test_missing_checkpoint_namespace_fails_closed(phase12_storage: StorageConfig) -> None:
    missing = phase12_storage.missing_namespace_probe()
    with pytest.raises(RuntimeError, match="Missing or shadowed"):
        missing.validate()


def register(client: TestClient, records: OwnedRecords, suffix: str, role: str = "doctor") -> dict:
    payload = {
        "email": f"phase12-{suffix}-{uuid.uuid4().hex}@example.com",
        "password": "Synthetic-only-password-12",
        "full_name": "Phase12 Lifecycle Probe",
        "role": role,
    }
    if role == "admin":
        from app.db.session import SessionLocal
        from app.schemas.user import UserCreate, UserPublic
        from app.services.auth_service import AuthService

        with SessionLocal() as session:
            user = UserPublic.model_validate(
                AuthService(session).provision_admin(UserCreate(**payload))
            ).model_dump(mode="json")
    else:
        # AUD-006: only an authenticated administrator can create accounts.
        admin = register(client, records, f"{suffix}-admin", "admin")
        login = client.post(
            "/api/v1/auth/login",
            data={"username": admin["email"], "password": payload["password"]},
        )
        assert login.status_code == 200, login.text
        response = client.post(
            "/api/v1/auth/register",
            json=payload,
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )
        assert response.status_code == 201, response.text
        user = response.json()
    records.track("users", user["id"])
    return user


def test_real_api_commits_are_visible_and_cleanup_is_explicitly_scoped(
    phase12_client: TestClient,
    phase12_records: OwnedRecords,
) -> None:
    from app.db.session import SessionLocal

    owner = OwnedRecords.capture(SessionLocal)
    first = register(phase12_client, owner, "owned")
    second = register(phase12_client, phase12_records, "other-owner")
    first_id, second_id = uuid.UUID(first["id"]), uuid.UUID(second["id"])
    try:
        assert owner.exists("users", first_id)
        assert owner.exists("users", second_id)
        owner.cleanup()
        assert not owner.exists("users", first_id)
        assert owner.exists("users", second_id), "Cleanup deleted another owner's record"
    finally:
        owner.cleanup()


def test_cleanup_preserves_audit_and_removes_only_owned_business_records(
    phase12_client: TestClient,
    phase12_records: OwnedRecords,
) -> None:
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models.audit_event import AuditEvent

    admin = register(phase12_client, phase12_records, "audit-owner", "admin")
    login = phase12_client.post(
        "/api/v1/auth/login",
        data={
            "username": admin["email"],
            "password": "Synthetic-only-password-12",
        },
    )
    assert login.status_code == 200
    key = f"phase12-lifecycle-{uuid.uuid4()}"
    response = phase12_client.post(
        "/api/v1/patients",
        headers={
            "Authorization": f"Bearer {login.json()['access_token']}",
            "Idempotency-Key": key,
        },
        json={
            "first_name": "Synthetic",
            "last_name": "Lifecycle",
            "date_of_birth": "1990-01-01",
            "sex": "unspecified",
            "phone_number": "000-lifecycle-probe",
        },
    )
    assert response.status_code == 201, response.text
    patient_id = uuid.UUID(response.json()["id"])
    phase12_records.track("patients", patient_id)
    phase12_records.track_idempotency_key(key, "POST /api/v1/patients")
    with SessionLocal() as session:
        audit = session.scalar(select(AuditEvent).where(AuditEvent.entity_id == patient_id))
        assert audit is not None
        audit_id = audit.id
    phase12_records.cleanup()
    assert not phase12_records.exists("patients", patient_id)
    assert phase12_records.exists("audit_events", audit_id)
    assert phase12_records.exists("users", uuid.UUID(admin["id"]))


def test_owned_records_refuse_preexisting_and_audit_rows(
    phase12_records: OwnedRecords,
) -> None:
    with pytest.raises(ValueError, match="eligible"):
        phase12_records.track("audit_events", uuid.uuid4())
    with pytest.raises(ValueError, match="eligible"):
        phase12_records.track("checkpoints", uuid.uuid4())
    # A captured pre-existing UUID cannot be claimed, even if supplied by a caller.
    identifier = uuid.uuid4()
    phase12_records.baseline["users"].add(identifier)
    with pytest.raises(ValueError, match="pre-existing"):
        phase12_records.track("users", identifier)


def test_connected_client_retains_real_auth_dependencies(phase12_client: TestClient) -> None:
    assert phase12_client.app.dependency_overrides == {}
    assert phase12_client.get("/api/v1/users/me").status_code == 401
    assert phase12_client.app.state.graph_runtime is not None
    assert phase12_client.app.state.rag_runtime is not None
