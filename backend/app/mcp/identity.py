"""Trusted MCP caller identity.

The model supplies tool arguments. It does not supply this object.

Phase 9 (Option A) builds the caller in application code before the MCP
client sends the request. A later phase that lets a live LangGraph node
call tools must copy ``actor_id`` and ``encounter_id`` from the workflow
state captured at workflow start. It must not parse a JWT inside the graph
and must not accept ``user_id`` or ``role`` from the model.

``role`` is intentionally absent. The gateway loads the user row and uses
the role stored in PostgreSQL.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from app.mcp.errors import McpErrorCode, McpToolError
from app.mcp.profiles import McpCapabilityProfile
from app.models.user import User

_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
_IGNORED_META_KEYS = frozenset({"role", "doctor_id", "user_role", "progressToken"})


@dataclass(frozen=True, slots=True)
class McpCaller:
    """Authenticated application identity for one MCP call."""

    user_id: uuid.UUID
    request_id: str
    capability_profile: McpCapabilityProfile
    workflow_id: uuid.UUID | None = None
    encounter_id: uuid.UUID | None = None

    @classmethod
    def for_user(
        cls,
        user: User,
        *,
        request_id: str,
        capability_profile: McpCapabilityProfile,
        workflow_id: uuid.UUID | None = None,
        encounter_id: uuid.UUID | None = None,
    ) -> McpCaller:
        """Build a caller from a user the application has already authenticated."""

        if not _REQUEST_ID.fullmatch(request_id):
            raise McpToolError(McpErrorCode.INVALID_ARGUMENT, "The request id is invalid.")
        return cls(
            user_id=user.id,
            request_id=request_id,
            capability_profile=capability_profile,
            workflow_id=workflow_id,
            encounter_id=encounter_id,
        )

    def meta(self) -> dict[str, str]:
        payload = {
            "user_id": str(self.user_id),
            "request_id": self.request_id,
            "capability_profile": self.capability_profile.value,
        }
        if self.workflow_id is not None:
            payload["workflow_id"] = str(self.workflow_id)
        if self.encounter_id is not None:
            payload["encounter_id"] = str(self.encounter_id)
        return payload


def parse_caller_meta(meta: Mapping[str, object] | None) -> McpCaller:
    """Read identity from application-supplied request metadata.

    ``role`` and ``doctor_id`` are ignored when present. Authorization uses
    the user row loaded by the gateway.
    """

    if not meta:
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.")

    user_id = _required_uuid(meta.get("user_id"), missing_is_unauthorized=True)
    request_id = meta.get("request_id")
    if not isinstance(request_id, str) or _REQUEST_ID.fullmatch(request_id) is None:
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.")

    profile_raw = meta.get("capability_profile")
    if not isinstance(profile_raw, str):
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.")
    try:
        profile = McpCapabilityProfile(profile_raw)
    except ValueError as exc:
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.") from exc

    workflow_id = _optional_uuid(meta.get("workflow_id"))
    encounter_id = _optional_uuid(meta.get("encounter_id"))
    return McpCaller(
        user_id=user_id,
        request_id=request_id,
        capability_profile=profile,
        workflow_id=workflow_id,
        encounter_id=encounter_id,
    )


def _required_uuid(value: object, *, missing_is_unauthorized: bool) -> uuid.UUID:
    if not isinstance(value, str) or not value:
        code = (
            McpErrorCode.UNAUTHORIZED
            if missing_is_unauthorized
            else McpErrorCode.VALIDATION_ERROR
        )
        message = (
            "Authentication is required."
            if missing_is_unauthorized
            else "The tool arguments are invalid."
        )
        raise McpToolError(code, message)
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        code = (
            McpErrorCode.UNAUTHORIZED
            if missing_is_unauthorized
            else McpErrorCode.VALIDATION_ERROR
        )
        message = (
            "Authentication is required."
            if missing_is_unauthorized
            else "The tool arguments are invalid."
        )
        raise McpToolError(code, message) from exc


def _optional_uuid(value: object) -> uuid.UUID | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.")
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise McpToolError(McpErrorCode.UNAUTHORIZED, "Authentication is required.") from exc


def meta_without_privileges(meta: Mapping[str, object] | None) -> dict[str, object] | None:
    """Drop privilege claims before identity parsing. Kept for tests and adapters."""

    if meta is None:
        return None
    return {key: value for key, value in meta.items() if key not in _IGNORED_META_KEYS}
