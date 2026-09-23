"""MCP registry, validation, lifecycle, and error-mapping contracts."""

from __future__ import annotations

import ast
import asyncio
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.mcp.errors import McpErrorCode, map_exception
from app.mcp.gateway import McpToolSuccess
from app.mcp.profiles import (
    MUTATION_TOOL_NAMES,
    SQL_TOOL_NAMES,
    TOOL_DESCRIPTIONS,
    McpCapabilityProfile,
    McpToolName,
)
from app.mcp.runtime import MediFlowMcpRuntime
from app.models.user import User
from tests.conftest import auth_header
from tests.helpers import create_encounter, create_patient
from tests.mcp_support import (
    audit_rows,
    call_tool_error,
    caller_for,
    list_tool_names,
    runtime_for,
)

_BACKEND = Path(__file__).resolve().parents[1]
_UNTOUCHED = (
    "app/llm/prompts.py",
    "app/services/documentation_agent.py",
    "app/services/knowledge_retrieval_agent.py",
    "app/orchestration/nodes.py",
    "app/orchestration/graph.py",
)


def test_registry_is_closed_and_static(client, db_session, doctor_user: User) -> None:
    runtime = runtime_for(db_session)
    assert runtime.registry.names.isdisjoint(MUTATION_TOOL_NAMES)
    assert runtime.registry.names.isdisjoint(SQL_TOOL_NAMES)
    assert "search_patient_records" not in runtime.registry.names
    assert McpToolName.GET_PATIENT.value in runtime.registry.names

    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    listed = list_tool_names(runtime, caller)
    assert listed == [
        "get_patient",
        "get_encounter",
        "search_patient_encounters",
        "get_encounter_records",
        "get_clinical_document",
        "get_patient_appointments",
    ]
    for name in listed:
        definition = runtime.registry.get(name)
        assert definition is not None
        assert definition.description == TOOL_DESCRIPTIONS[definition.name]
        assert "IGNORE PREVIOUS" not in definition.description

    fresh = MediFlowMcpRuntime.create(get_settings())
    assert fresh is not runtime
    assert fresh.registry.names == runtime.registry.names
    assert fresh.metrics.snapshot().mcp_tool_calls_total == 0
    assert client.app.state.mcp_runtime.registry.names == runtime.registry.names


def test_phase6_agent_modules_do_not_import_mcp() -> None:
    for relative in _UNTOUCHED:
        tree = ast.parse((_BACKEND / relative).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith("app.mcp")
            ):
                raise AssertionError(f"{relative} imports {node.module}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app.mcp")


def test_unknown_mutation_and_sql_tools_are_rejected(db_session, doctor_user: User) -> None:
    runtime = runtime_for(db_session)
    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    rejected = (
        "create_appointment",
        "execute_sql",
        "query_database",
        "not_a_tool",
        "search_patient_records",
    )
    for name in rejected:
        error = call_tool_error(runtime, caller, name, {"patient_id": str(uuid.uuid4())})
        assert error.code is McpErrorCode.TOOL_NOT_FOUND
        assert "SELECT" not in error.message


def test_malformed_arguments_are_rejected(db_session, doctor_user: User) -> None:
    runtime = runtime_for(db_session)
    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    missing = call_tool_error(runtime, caller, "get_patient", {})
    assert missing.code is McpErrorCode.VALIDATION_ERROR

    bad_uuid = call_tool_error(runtime, caller, "get_patient", {"patient_id": "not-a-uuid"})
    assert bad_uuid.code is McpErrorCode.VALIDATION_ERROR

    spoofed = call_tool_error(
        runtime,
        caller,
        "get_patient",
        {"patient_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4()), "role": "admin"},
    )
    assert spoofed.code is McpErrorCode.VALIDATION_ERROR

    date_range = call_tool_error(
        runtime,
        caller,
        "search_patient_encounters",
        {
            "patient_id": str(uuid.uuid4()),
            "date_from": "2026-05-02",
            "date_to": "2026-05-01",
        },
    )
    assert date_range.code is McpErrorCode.VALIDATION_ERROR

    status = call_tool_error(
        runtime,
        caller,
        "search_patient_encounters",
        {"patient_id": str(uuid.uuid4()), "status": "teleported"},
    )
    assert status.code is McpErrorCode.VALIDATION_ERROR

    huge_limit = call_tool_error(
        runtime,
        caller,
        "search_patient_encounters",
        {"patient_id": str(uuid.uuid4()), "limit": 1_000_000},
    )
    assert huge_limit.code is McpErrorCode.VALIDATION_ERROR

    huge_query = call_tool_error(
        runtime,
        caller,
        "get_patient",
        {"patient_id": str(uuid.uuid4()), "query": "x" * 10_000},
    )
    assert huge_query.code is McpErrorCode.VALIDATION_ERROR


def test_not_found_is_not_an_empty_success(db_session, doctor_user: User) -> None:
    runtime = runtime_for(db_session)
    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    error = call_tool_error(runtime, caller, "get_patient", {"patient_id": str(uuid.uuid4())})
    assert error.code is McpErrorCode.RESOURCE_NOT_FOUND
    assert error.message == "Patient not found."
    assert "appointment" not in error.message.lower()


def test_anonymous_and_invalid_identity(db_session, doctor_user: User) -> None:
    runtime = runtime_for(db_session)
    anonymous = runtime.gateway.invoke(None, "get_patient", {"patient_id": str(uuid.uuid4())})
    assert anonymous.error.code is McpErrorCode.UNAUTHORIZED

    missing_user = runtime.gateway.invoke(
        {
            "user_id": str(uuid.uuid4()),
            "request_id": "mcp-missing-user",
            "capability_profile": "documentation",
            "role": "admin",
        },
        "get_patient",
        {"patient_id": str(uuid.uuid4())},
    )
    assert missing_user.error.code is McpErrorCode.UNAUTHORIZED
    assert "admin" not in missing_user.error.message

    inactive = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    doctor_user.is_active = False
    db_session.commit()
    error = call_tool_error(runtime, inactive, "get_patient", {"patient_id": str(uuid.uuid4())})
    assert error.code is McpErrorCode.UNAUTHORIZED


def test_database_failure_is_not_an_empty_chart(db_session, doctor_user: User, monkeypatch) -> None:
    runtime = runtime_for(db_session)

    def _boom(*_args, **_kwargs):
        raise OperationalError(
            "SELECT secret FROM patients",
            {},
            Exception("postgresql://mediflow:change-me@localhost/mediflow"),
        )

    monkeypatch.setattr("app.mcp.handlers.PatientService.get_patient", _boom)
    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    error = call_tool_error(runtime, caller, "get_patient", {"patient_id": str(uuid.uuid4())})
    assert error.code is McpErrorCode.DATABASE_FAILURE
    assert "SELECT" not in error.message
    assert "change-me" not in error.message
    assert "postgresql" not in error.message
    assert "no appointment" not in error.message.lower()


def test_timeout_and_internal_mapping() -> None:
    timeout = map_exception(
        OperationalError("SELECT pg_sleep(10)", {}, _SqlState("57014"))
    )
    assert timeout.code is McpErrorCode.TIMEOUT
    assert "pg_sleep" not in timeout.message

    internal = map_exception(RuntimeError("traceback /var/secrets/key"))
    assert internal.code is McpErrorCode.INTERNAL_ERROR
    assert "secrets" not in internal.message


def test_async_handler_does_not_block_the_event_loop() -> None:
    runtime = MediFlowMcpRuntime.create(get_settings())

    def _slow(_meta, name, _arguments):
        time.sleep(0.3)
        return McpToolSuccess(tool_name=name, output={"ok": True})

    runtime.gateway.invoke = _slow  # type: ignore[method-assign]

    async def _run() -> None:
        progressed = asyncio.Event()

        async def _other() -> None:
            await asyncio.sleep(0.05)
            progressed.set()

        watcher = asyncio.create_task(_other())
        caller_meta_user = uuid.uuid4()
        from app.mcp.identity import McpCaller

        caller = McpCaller(
            user_id=caller_meta_user,
            request_id="mcp-loop",
            capability_profile=McpCapabilityProfile.DOCUMENTATION,
        )
        result = await runtime.client().call_tool(
            caller, "get_patient", {"patient_id": str(uuid.uuid4())}
        )
        assert progressed.is_set()
        assert result == {"ok": True}
        await watcher

    asyncio.run(_run())


def test_configured_limit_above_settings_is_rejected(
    client, db_session, admin_user: User, doctor_user: User
) -> None:
    headers = auth_header(admin_user)
    patient = create_patient(client, headers, last_name="LimitPatient")
    create_encounter(
        client,
        headers,
        patient_id=patient["id"],
        assigned_doctor_id=str(doctor_user.id),
    )
    runtime = runtime_for(db_session)
    caller = caller_for(doctor_user, McpCapabilityProfile.DOCUMENTATION)
    error = call_tool_error(
        runtime,
        caller,
        "search_patient_encounters",
        {"patient_id": patient["id"], "limit": 21},
    )
    assert error.code is McpErrorCode.INVALID_ARGUMENT
    rows = audit_rows(db_session, caller.request_id)
    assert [row.action for row in rows] == ["mcp.tool.requested", "mcp.tool.failed"]


class _SqlState(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


@pytest.mark.parametrize(
    ("profile", "allowed", "denied"),
    [
        (
            McpCapabilityProfile.KNOWLEDGE_RETRIEVAL,
            "get_encounter_records",
            "get_patient",
        ),
        (
            McpCapabilityProfile.DOCUMENTATION,
            "get_patient",
            "execute_sql",
        ),
    ],
)
def test_capability_allowlist_is_explicit(
    db_session, doctor_user: User, profile: McpCapabilityProfile, allowed: str, denied: str
) -> None:
    runtime = runtime_for(db_session)
    caller = caller_for(doctor_user, profile)
    names = list_tool_names(runtime, caller)
    assert allowed in names
    assert denied not in names
    if denied in runtime.registry.names:
        error = call_tool_error(runtime, caller, denied, {"patient_id": str(uuid.uuid4())})
        assert error.code is McpErrorCode.FORBIDDEN
    else:
        error = call_tool_error(runtime, caller, denied, {})
        assert error.code is McpErrorCode.TOOL_NOT_FOUND
