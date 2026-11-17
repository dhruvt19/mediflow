"""Concurrent MCP calls must not share caller identity."""

from __future__ import annotations

import threading
import uuid

from sqlalchemy import select

from app.core.config import get_settings
from app.mcp.handlers import handle_get_patient
from app.mcp.profiles import McpCapabilityProfile
from app.mcp.runtime import MediFlowMcpRuntime
from app.models.audit_event import AuditEvent
from app.models.enums import UserRole
from app.models.user import User
from tests.conftest import TestingSessionLocal
from tests.mcp_support import caller_for
from tests.raw_factories import make_encounter, make_patient, make_user


def test_simultaneous_calls_keep_identity(raw_session_factory, monkeypatch) -> None:
    setup = raw_session_factory()
    # Names sort after the user-directory fixtures ("Dr. Test Doctor",
    # "Test Administrator"). Audit rows are append-only, so these users
    # cannot be deleted, and an earlier name would push a fixture off the
    # default 20-row listing.
    doctor_a = make_user(setup, role=UserRole.DOCTOR, full_name="Zz MCP Race Doctor A")
    doctor_b = make_user(setup, role=UserRole.DOCTOR, full_name="Zz MCP Race Doctor B")
    patient_a = make_patient(setup, created_by_id=doctor_a.id)
    patient_b = make_patient(setup, created_by_id=doctor_b.id)
    encounter_a = make_encounter(
        setup,
        patient_id=patient_a.id,
        assigned_doctor_id=doctor_a.id,
        created_by_id=doctor_a.id,
    )
    encounter_b = make_encounter(
        setup,
        patient_id=patient_b.id,
        assigned_doctor_id=doctor_b.id,
        created_by_id=doctor_b.id,
    )
    ids = {
        "doctor_a": doctor_a.id,
        "doctor_b": doctor_b.id,
        "patient_a": patient_a.id,
        "patient_b": patient_b.id,
        "encounter_a": encounter_a.id,
        "encounter_b": encounter_b.id,
    }
    setup.close()
    _run_race(ids, monkeypatch)


def _run_race(ids: dict[str, uuid.UUID], monkeypatch) -> None:
    request_ids = {name: f"mcp-race-{uuid.uuid4()}" for name in ("a", "b")}
    assert request_ids["a"] != request_ids["b"]
    audit_statement = select(AuditEvent).where(
        AuditEvent.action == "mcp.tool.succeeded",
        AuditEvent.event_metadata["request_id"].astext.in_(request_ids.values()),
    )
    # Establish ownership before either call: preserved history cannot satisfy
    # the assertions, and duplicate events must fail rather than overwrite.
    with TestingSessionLocal() as verify:
        assert not list(verify.scalars(audit_statement))

    barrier = threading.Barrier(2)

    def _wrapped(ctx, payload):
        barrier.wait(timeout=10)
        return handle_get_patient(ctx, payload)

    monkeypatch.setattr("app.mcp.registry.handle_get_patient", _wrapped)
    runtime = MediFlowMcpRuntime.create(get_settings(), session_factory=TestingSessionLocal)
    results: dict[str, object] = {}

    def _call(
        name: str,
        doctor_id: uuid.UUID,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID,
    ) -> None:
        session = TestingSessionLocal()
        try:
            doctor = session.get(User, doctor_id)
            if doctor is None:  # not an assert: the except below would swallow it
                raise RuntimeError(f"user {doctor_id} not found")
            caller = caller_for(
                doctor,
                McpCapabilityProfile.DOCUMENTATION,
                request_id=request_ids[name],
                encounter_id=encounter_id,
            )
            results[name] = runtime.gateway.invoke(
                caller.meta(),
                "get_patient",
                {"patient_id": str(patient_id)},
            )
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            results[name] = exc
        finally:
            session.close()

    threads = [
        threading.Thread(
            target=_call,
            args=("a", ids["doctor_a"], ids["patient_a"], ids["encounter_a"]),
        ),
        threading.Thread(
            target=_call,
            args=("b", ids["doctor_b"], ids["patient_b"], ids["encounter_b"]),
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)

    assert all(not thread.is_alive() for thread in threads), results
    assert results["a"].output["patient_id"] == str(ids["patient_a"])
    assert results["b"].output["patient_id"] == str(ids["patient_b"])
    assert results["a"].output["patient_id"] != results["b"].output["patient_id"]

    verify = TestingSessionLocal()
    try:
        rows = list(verify.execute(audit_statement).scalars().all())
        assert len(rows) == 2
        by_request = {row.event_metadata["request_id"]: row for row in rows}
        assert set(by_request) == set(request_ids.values())
        event_a = by_request[request_ids["a"]]
        event_b = by_request[request_ids["b"]]
        assert event_a.id != event_b.id
        assert event_a.actor_id == ids["doctor_a"]
        assert event_b.actor_id == ids["doctor_b"]
        assert event_a.event_metadata["encounter_id"] == str(ids["encounter_a"])
        assert event_b.event_metadata["encounter_id"] == str(ids["encounter_b"])
        assert event_a.event_metadata["resource_id"] == str(ids["patient_a"])
        assert event_b.event_metadata["resource_id"] == str(ids["patient_b"])
    finally:
        verify.close()
