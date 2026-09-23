"""Client-safe MCP error taxonomy.

Tool handlers and the gateway raise :class:`McpToolError`. The SDK adapter
returns ``error_code`` and ``message`` only. SQL text, driver exceptions,
stack traces, and connection URLs stay on the server.
"""

from __future__ import annotations

from enum import Enum

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import (
    AppError,
    AppointmentNotFoundError,
    ClinicalDocumentNotFoundError,
    EncounterNotFoundError,
    InactiveUserError,
    IntakeRecordNotFoundError,
    InvalidTokenError,
    NotAuthenticatedError,
    PatientNotFoundError,
    PermissionDeniedError,
    WorkflowNotFoundError,
)

_QUERY_CANCELED = "57014"

_NOT_FOUND_ERRORS = (
    PatientNotFoundError,
    EncounterNotFoundError,
    ClinicalDocumentNotFoundError,
    AppointmentNotFoundError,
    IntakeRecordNotFoundError,
    WorkflowNotFoundError,
)


class McpErrorCode(str, Enum):
    TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RESOURCE_SCOPE_VIOLATION = "RESOURCE_SCOPE_VIOLATION"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    DATABASE_FAILURE = "DATABASE_FAILURE"
    TIMEOUT = "TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


_DENIED_CODES = frozenset(
    {
        McpErrorCode.UNAUTHORIZED,
        McpErrorCode.FORBIDDEN,
        McpErrorCode.RESOURCE_NOT_FOUND,
        McpErrorCode.RESOURCE_SCOPE_VIOLATION,
    }
)


class McpToolError(Exception):
    """Safe failure returned to an MCP caller.

    ``message`` is the only text that may cross the tool boundary.
    """

    def __init__(self, code: McpErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)

    @property
    def denied(self) -> bool:
        return self.code in _DENIED_CODES


def map_exception(exc: Exception) -> McpToolError:
    """Collapse an internal exception into a client-safe tool error."""

    if isinstance(exc, McpToolError):
        return exc
    if isinstance(exc, _NOT_FOUND_ERRORS):
        return McpToolError(McpErrorCode.RESOURCE_NOT_FOUND, exc.message)
    if isinstance(exc, PermissionDeniedError):
        return McpToolError(McpErrorCode.FORBIDDEN, exc.message)
    if isinstance(exc, NotAuthenticatedError | InvalidTokenError | InactiveUserError):
        return McpToolError(McpErrorCode.UNAUTHORIZED, "Could not validate credentials.")
    if isinstance(exc, ValidationError):
        return McpToolError(McpErrorCode.VALIDATION_ERROR, "The tool arguments are invalid.")
    if isinstance(exc, SQLAlchemyError):
        if _sqlstate(exc) == _QUERY_CANCELED:
            return McpToolError(McpErrorCode.TIMEOUT, "The tool call timed out.")
        return McpToolError(
            McpErrorCode.DATABASE_FAILURE,
            "The patient record store is unavailable.",
        )
    if isinstance(exc, AppError):
        return McpToolError(
            McpErrorCode.INTERNAL_ERROR,
            "The tool call could not be completed.",
        )
    return McpToolError(McpErrorCode.INTERNAL_ERROR, "The tool call could not be completed.")


def _sqlstate(exc: BaseException) -> str | None:
    orig = getattr(exc, "orig", None)
    state = getattr(orig, "sqlstate", None)
    return state if isinstance(state, str) else None
