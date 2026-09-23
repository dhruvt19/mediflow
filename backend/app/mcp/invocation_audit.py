"""Audit metadata for one MCP invocation.

Uses :class:`app.services.audit_service.AuditService` on the caller's
session. This module does not commit. The gateway owns the transaction.

Metadata is an allow-list. Prompts, document bodies, names, and secrets
are not fields on that list, so they cannot be written by this adapter.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.models.enums import AuditAction, AuditOutcome
from app.services.audit_service import AuditService

_ENTITY_TYPE = "mcp_tool"

_ALLOWED_KEYS = frozenset(
    {
        "request_id",
        "role",
        "workflow_id",
        "encounter_id",
        "tool_name",
        "status",
        "error_code",
        "duration_ms",
        "capability_profile",
        "resource_id",
    }
)


class McpInvocationAudit:
    def __init__(self, session: Session) -> None:
        self._audit = AuditService(session)

    def requested(
        self,
        *,
        actor_id: uuid.UUID | None,
        invocation_id: uuid.UUID,
        metadata: dict[str, object],
    ) -> None:
        self._write(
            actor_id=actor_id,
            invocation_id=invocation_id,
            action=AuditAction.MCP_TOOL_REQUESTED,
            outcome=AuditOutcome.SUCCESS,
            status="requested",
            metadata=metadata,
        )

    def succeeded(
        self,
        *,
        actor_id: uuid.UUID | None,
        invocation_id: uuid.UUID,
        metadata: dict[str, object],
    ) -> None:
        self._write(
            actor_id=actor_id,
            invocation_id=invocation_id,
            action=AuditAction.MCP_TOOL_SUCCEEDED,
            outcome=AuditOutcome.SUCCESS,
            status="succeeded",
            metadata=metadata,
        )

    def denied(
        self,
        *,
        actor_id: uuid.UUID | None,
        invocation_id: uuid.UUID,
        metadata: dict[str, object],
    ) -> None:
        self._write(
            actor_id=actor_id,
            invocation_id=invocation_id,
            action=AuditAction.MCP_TOOL_DENIED,
            outcome=AuditOutcome.FAILURE,
            status="denied",
            metadata=metadata,
        )

    def failed(
        self,
        *,
        actor_id: uuid.UUID | None,
        invocation_id: uuid.UUID,
        metadata: dict[str, object],
    ) -> None:
        self._write(
            actor_id=actor_id,
            invocation_id=invocation_id,
            action=AuditAction.MCP_TOOL_FAILED,
            outcome=AuditOutcome.FAILURE,
            status="failed",
            metadata=metadata,
        )

    def _write(
        self,
        *,
        actor_id: uuid.UUID | None,
        invocation_id: uuid.UUID,
        action: AuditAction,
        outcome: AuditOutcome,
        status: str,
        metadata: dict[str, object],
    ) -> None:
        safe = {key: value for key, value in metadata.items() if key in _ALLOWED_KEYS}
        safe["status"] = status
        self._audit.record(
            actor_id=actor_id,
            action=action.value,
            entity_type=_ENTITY_TYPE,
            entity_id=invocation_id,
            outcome=outcome,
            metadata=safe,
        )
