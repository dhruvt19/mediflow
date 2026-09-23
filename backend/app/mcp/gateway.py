"""Synchronous MCP dispatch.

The official SDK calls this through ``asyncio.to_thread``. The method itself
uses the existing sync SQLAlchemy session and application services. It does
not commit from a tool handler; this gateway commits the audit transaction
once, after the outcome is known.

A failure rolls the transaction back before the denial or failure audit is
written, so a rolled-back read cannot leave a success audit behind.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db import session as db_session
from app.mcp.errors import McpErrorCode, McpToolError, map_exception
from app.mcp.handlers import McpHandlerContext
from app.mcp.identity import McpCaller, parse_caller_meta
from app.mcp.invocation_audit import McpInvocationAudit
from app.mcp.metrics import McpMetrics
from app.mcp.registry import McpToolDescriptor, McpToolRegistry
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository

logger = get_logger(__name__)

_LIST_TOOLS = "tools_list"
_ALLOWED_ROLES = frozenset({UserRole.DOCTOR, UserRole.ADMIN})
_RESOURCE_KEYS = ("clinical_document_id", "encounter_id", "patient_id")


@dataclass(frozen=True, slots=True)
class McpToolSuccess:
    tool_name: str
    output: dict[str, Any]


@dataclass(frozen=True, slots=True)
class McpToolFailure:
    error: McpToolError
    tool_name: str


McpOutcome = McpToolSuccess | McpToolFailure


class McpGateway:
    def __init__(
        self,
        settings: Settings,
        registry: McpToolRegistry,
        metrics: McpMetrics,
        *,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._metrics = metrics
        self._session_factory = session_factory

    @property
    def registry(self) -> McpToolRegistry:
        return self._registry

    @property
    def metrics(self) -> McpMetrics:
        return self._metrics

    def list_tools(
        self, meta: Mapping[str, object] | None
    ) -> list[McpToolDescriptor] | McpToolFailure:
        started = time.perf_counter()
        invocation_id = uuid.uuid4()
        session, owns = self._open_session()
        caller: McpCaller | None = None
        actor_id: uuid.UUID | None = None
        role: str | None = None
        try:
            self._apply_timeout(session)
            caller = parse_caller_meta(meta)
            user = self._load_user(session, caller.user_id)
            actor_id = user.id
            role = user.role.value
            self._audit(session).requested(
                actor_id=actor_id,
                invocation_id=invocation_id,
                metadata=self._base_metadata(caller, _LIST_TOOLS, None),
            )
            descriptors = list(self._registry.visible_to(caller.capability_profile))
            self._audit(session).succeeded(
                actor_id=actor_id,
                invocation_id=invocation_id,
                metadata=self._base_metadata(caller, _LIST_TOOLS, None, user=user),
            )
            session.commit()
            self._metrics.record(denied=False, failed=False, latency_ms=_latency(started))
            logger.info(
                "MCP tool list succeeded (user_id=%s, request_id=%s, profile=%s, count=%s)",
                user.id,
                caller.request_id,
                caller.capability_profile.value,
                len(descriptors),
            )
            return descriptors
        except Exception as exc:
            return self._fail(
                session,
                exc,
                invocation_id=invocation_id,
                caller=caller,
                actor_id=actor_id,
                tool_name=_LIST_TOOLS,
                arguments={},
                started=started,
                role=role,
            )
        finally:
            if owns:
                session.close()

    def invoke(
        self,
        meta: Mapping[str, object] | None,
        tool_name: str,
        arguments: Mapping[str, object] | None,
    ) -> McpOutcome:
        started = time.perf_counter()
        invocation_id = uuid.uuid4()
        safe_name = tool_name if isinstance(tool_name, str) else "invalid"
        payload = arguments if isinstance(arguments, Mapping) else {}
        session, owns = self._open_session()
        caller: McpCaller | None = None
        actor_id: uuid.UUID | None = None
        role: str | None = None
        try:
            self._apply_timeout(session)
            caller = parse_caller_meta(meta)
            user = self._load_user(session, caller.user_id)
            actor_id = user.id
            role = user.role.value
            resource_id = _resource_id(payload)
            self._audit(session).requested(
                actor_id=actor_id,
                invocation_id=invocation_id,
                metadata=self._base_metadata(caller, safe_name, resource_id, user=user),
            )
            if not isinstance(arguments, Mapping):
                raise McpToolError(McpErrorCode.VALIDATION_ERROR, "The tool arguments are invalid.")
            definition = self._registry.get(safe_name)
            if definition is None:
                raise McpToolError(
                    McpErrorCode.TOOL_NOT_FOUND,
                    "The requested tool does not exist.",
                )
            if caller.capability_profile not in definition.profiles:
                raise McpToolError(
                    McpErrorCode.FORBIDDEN,
                    "You do not have permission to perform this action.",
                )
            parsed = definition.input_model.model_validate(dict(arguments))
            context = McpHandlerContext(
                session=session,
                user=user,
                caller=caller,
                max_results=self._settings.mcp_max_result_limit,
                retrieved_at=datetime.now(UTC),
            )
            produced = definition.handle(context, parsed)
            validated = definition.output_model.model_validate(produced)
            output = validated.model_dump(mode="json")
            self._audit(session).succeeded(
                actor_id=actor_id,
                invocation_id=invocation_id,
                metadata=self._base_metadata(
                    caller,
                    definition.name.value,
                    resource_id,
                    user=user,
                    duration_ms=_latency(started),
                ),
            )
            session.commit()
            latency_ms = _latency(started)
            self._metrics.record(denied=False, failed=False, latency_ms=latency_ms)
            logger.info(
                "MCP tool succeeded (tool=%s, user_id=%s, request_id=%s, duration_ms=%s)",
                definition.name.value,
                user.id,
                caller.request_id,
                latency_ms,
            )
            return McpToolSuccess(tool_name=definition.name.value, output=output)
        except Exception as exc:
            return self._fail(
                session,
                exc,
                invocation_id=invocation_id,
                caller=caller,
                actor_id=actor_id,
                tool_name=safe_name,
                arguments=payload,
                started=started,
                role=role,
            )
        finally:
            if owns:
                session.close()

    def _fail(
        self,
        session: Session,
        exc: Exception,
        *,
        invocation_id: uuid.UUID,
        caller: McpCaller | None,
        actor_id: uuid.UUID | None,
        tool_name: str,
        arguments: Mapping[str, object],
        started: float,
        role: str | None,
    ) -> McpToolFailure:
        mapped = map_exception(exc)
        latency_ms = _latency(started)
        self._metrics.record(denied=mapped.denied, failed=not mapped.denied, latency_ms=latency_ms)
        logger.warning(
            "MCP tool %s (tool=%s, user_id=%s, request_id=%s, error_code=%s, "
            "error_type=%s, duration_ms=%s)",
            "denied" if mapped.denied else "failed",
            _audit_tool_name(tool_name),
            actor_id,
            None if caller is None else caller.request_id,
            mapped.code.value,
            type(exc).__name__,
            latency_ms,
        )
        self._write_failure_audit(
            session,
            mapped,
            invocation_id=invocation_id,
            caller=caller,
            actor_id=actor_id,
            tool_name=tool_name,
            resource_id=_resource_id(arguments),
            duration_ms=latency_ms,
            role=role,
        )
        return McpToolFailure(error=mapped, tool_name=_audit_tool_name(tool_name))

    def _write_failure_audit(
        self,
        session: Session,
        error: McpToolError,
        *,
        invocation_id: uuid.UUID,
        caller: McpCaller | None,
        actor_id: uuid.UUID | None,
        tool_name: str,
        resource_id: str | None,
        duration_ms: int,
        role: str | None,
    ) -> None:
        try:
            session.rollback()
            metadata = self._base_metadata(
                caller,
                tool_name,
                resource_id,
                duration_ms=duration_ms,
                error_code=error.code.value,
                role=role,
            )
            audit = self._audit(session)
            audit.requested(actor_id=actor_id, invocation_id=invocation_id, metadata=metadata)
            if error.denied:
                audit.denied(actor_id=actor_id, invocation_id=invocation_id, metadata=metadata)
            else:
                audit.failed(actor_id=actor_id, invocation_id=invocation_id, metadata=metadata)
            session.commit()
        except SQLAlchemyError:
            session.rollback()
            logger.warning(
                "MCP audit write failed (tool=%s, error_code=%s)",
                _audit_tool_name(tool_name),
                error.code.value,
            )

    def _open_session(self) -> tuple[Session, bool]:
        if self._session_factory is not None:
            return self._session_factory(), True
        return db_session.SessionLocal(), True

    def _apply_timeout(self, session: Session) -> None:
        session.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": str(self._settings.mcp_statement_timeout_ms)},
        )

    def _load_user(self, session: Session, user_id: uuid.UUID) -> User:
        user = UserRepository(session).get_by_id(user_id)
        if user is None or not user.is_active:
            raise McpToolError(McpErrorCode.UNAUTHORIZED, "Could not validate credentials.")
        if user.role not in _ALLOWED_ROLES:
            raise McpToolError(
                McpErrorCode.FORBIDDEN,
                "You do not have permission to perform this action.",
            )
        return user

    def _audit(self, session: Session) -> McpInvocationAudit:
        return McpInvocationAudit(session)

    def _base_metadata(
        self,
        caller: McpCaller | None,
        tool_name: str,
        resource_id: str | None,
        *,
        user: User | None = None,
        duration_ms: int | None = None,
        error_code: str | None = None,
        role: str | None = None,
    ) -> dict[str, object]:
        metadata: dict[str, object] = {"tool_name": _audit_tool_name(tool_name)}
        if caller is not None:
            metadata["request_id"] = caller.request_id
            metadata["capability_profile"] = caller.capability_profile.value
            if caller.workflow_id is not None:
                metadata["workflow_id"] = str(caller.workflow_id)
            if caller.encounter_id is not None:
                metadata["encounter_id"] = str(caller.encounter_id)
        if role is not None:
            metadata["role"] = role
        elif user is not None:
            metadata["role"] = user.role.value
        if resource_id is not None:
            metadata["resource_id"] = resource_id
        if duration_ms is not None:
            metadata["duration_ms"] = duration_ms
        if error_code is not None:
            metadata["error_code"] = error_code
        return metadata


def _latency(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _resource_id(arguments: Mapping[str, object]) -> str | None:
    for key in _RESOURCE_KEYS:
        value = arguments.get(key)
        if isinstance(value, uuid.UUID):
            return str(value)
        if isinstance(value, str):
            try:
                return str(uuid.UUID(value))
            except ValueError:
                return None
    return None


def _audit_tool_name(name: str) -> str:
    if name == _LIST_TOOLS:
        return name
    if len(name) <= 64 and name.replace("_", "").isalnum() and name[:1].isalpha():
        return name
    return "invalid"
