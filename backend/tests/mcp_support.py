"""Helpers for Phase 9 MCP tests."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.mcp.client import InProcessMcpClient
from app.mcp.errors import McpToolError
from app.mcp.identity import McpCaller
from app.mcp.profiles import McpCapabilityProfile
from app.mcp.runtime import MediFlowMcpRuntime
from app.models.audit_event import AuditEvent
from app.models.user import User


def runtime_for(db_session: Session) -> MediFlowMcpRuntime:
    """Runtime whose sessions are the test's SAVEPOINT-backed session.

    The gateway commits audit rows on this session. It must not close it:
    the fixture owns the connection.
    """

    return MediFlowMcpRuntime.create(
        get_settings(),
        session_factory=lambda: _BorrowedSession(db_session),
    )


class _BorrowedSession:
    """Delegate to the fixture session, but ignore close().

    ``McpGateway`` always closes the session it opened. Closing the shared
    test session would drop the outer transaction.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def __getattr__(self, name: str) -> Any:
        if name == "close":
            return lambda: None
        return getattr(self._session, name)


def caller_for(
    user: User,
    profile: McpCapabilityProfile,
    *,
    request_id: str | None = None,
    workflow_id: uuid.UUID | None = None,
    encounter_id: uuid.UUID | None = None,
) -> McpCaller:
    return McpCaller.for_user(
        user,
        request_id=request_id or f"mcp-{uuid.uuid4()}",
        capability_profile=profile,
        workflow_id=workflow_id,
        encounter_id=encounter_id,
    )


def call_tool(
    runtime: MediFlowMcpRuntime,
    caller: McpCaller,
    name: str,
    arguments: dict[str, object],
) -> dict[str, Any]:
    client: InProcessMcpClient = runtime.client()
    return asyncio.run(client.call_tool(caller, name, arguments))


def call_tool_error(
    runtime: MediFlowMcpRuntime,
    caller: McpCaller,
    name: str,
    arguments: dict[str, object],
) -> McpToolError:
    try:
        call_tool(runtime, caller, name, arguments)
    except McpToolError as exc:
        return exc
    raise AssertionError("tool call succeeded")


def list_tool_names(runtime: MediFlowMcpRuntime, caller: McpCaller) -> list[str]:
    client = runtime.client()
    tools = asyncio.run(client.list_tools(caller))
    return [tool.name for tool in tools]


def audit_rows(db_session: Session, request_id: str) -> list[AuditEvent]:
    rows = list(
        db_session.execute(select(AuditEvent).where(AuditEvent.action.like("mcp.tool.%")))
        .scalars()
        .all()
    )
    return [row for row in rows if row.event_metadata.get("request_id") == request_id]
