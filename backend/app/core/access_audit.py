"""Access audit (AUD-007): reads of patient health information and access denials.

The mutation audit trail (``AuditService``) records what changed. This module
adds the two things it could not see: who *looked at* a patient's record, and
who was *refused*.

Reads
    A GET handler that returns patient health information records one event
    through :class:`app.services.access_audit_service.AccessAuditService` in
    the request's own session and commits it before the response is built. A
    GET never writes anything else, so that commit carries only the audit row.
    If the write fails the read fails (500): patient data never leaves without
    its audit row, the same all-or-nothing rule mutations already follow.

Lists
    Unscoped lists (the patient directory, the encounter worklist, the
    document review queue) are not audited; opening any row they show is. A
    list scoped to ONE patient or encounter (medication or counselling history,
    a patient's files, an encounter's intake records or documents) writes ONE
    event per request on that patient/encounter carrying ``result_count`` -
    never one event per row. Reads of the audit log itself are never audited;
    an export writes a single ``audit_log.exported`` event.

Denials
    * a **403** - the caller's role may never perform the request - is recorded
      as ``access.permission_denied`` against the resource named by the route
      (or the route itself when it names none);
    * the **non-disclosing 404** for a row that exists but is outside the
      caller's scope is recorded as ``<entity>.access_denied``. Only the
      service that makes the scope decision knows which 404 that is, so it calls
      :func:`note_access_denied` just before raising its usual not-found error.
      A 404 for a row that does not exist is not recorded.

    :class:`AccessAuditMiddleware` writes the denial after the response has
    been sent, in its own short transaction: on a failure path the request's
    transaction is rolled back and must never be committed. A failed denial
    write is logged and swallowed. It must never turn a 403/404 into a 500 -
    for the hidden-row 404 that would reveal that the row exists - and writing
    after the response keeps the extra insert out of the response time.

At most one denial event, and one event per (action, entity) read, are written
per request. Metadata is an allow-list of identifiers, counters and route
templates: never names, clinical values, free text, query strings or file
contents.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field

from jwt import PyJWTError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.audit_vocabulary import ACCESS_METADATA_KEYS
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.middleware import SAFE_CORRELATION_ID
from app.models.enums import AuditAction, AuditOutcome
from app.security.jwt import decode_access_token

logger = get_logger(__name__)

#: Every key an access-audit event may carry. Values are identifiers, counts,
#: booleans or closed-vocabulary strings; see :func:`safe_access_metadata`.
_MAX_TEXT_VALUE = 200
_MAX_LIST_ITEM = 64

_DENIAL_STATUSES = frozenset({403, 404})
_MAX_ERROR_BODY = 4096
_ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_SAFE_CORRELATION = SAFE_CORRELATION_ID  # the same rule the middleware applies (AUD-016)

#: URL collection segment -> the ``entity_type`` the audit trail already uses.
_COLLECTION_ENTITY_TYPES = {
    "patients": "patient",
    "encounters": "encounter",
    "clinical-documents": "clinical_document",
    "intake-records": "intake_record",
    "medication-records": "medication_record",
    "counselling-sessions": "counselling_session",
    "patient-files": "patient_file",
    "files": "patient_file",
    "appointments": "appointment",
    "invoices": "invoice",
    "clinical-proposals": "clinical_proposal",
    "communication-drafts": "communication_draft",
    "patient-tasks": "patient_task",
    "patient-intake": "patient_intake_session",
    "pre-visit-summaries": "pre_visit_summary",
    "workflows": "workflow",
    "users": "user",
}
#: A 403 on a route that names no resource is recorded against the route: a
#: stable id per "METHOD /template", so every denial on it shares one entity_id.
ROUTE_ENTITY_TYPE = "api_route"
_ROUTE_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "urn:mediflow:api-route")


def route_entity_id(method: str, route: str) -> uuid.UUID:
    """Stable ``entity_id`` for denials on a route that names no resource."""

    return uuid.uuid5(_ROUTE_NAMESPACE, f"{method} {route}")


@dataclass(slots=True)
class _NotedDenial:
    actor_id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID


@dataclass(slots=True)
class _RequestAuditState:
    """Mutable per-request holder.

    Sync handlers run in a worker thread on a *copy* of the request context,
    so a ``ContextVar.set`` there would never reach the middleware. Mutating
    this shared object does.
    """

    correlation_id: str | None = None
    denial: _NotedDenial | None = None
    reads: set[tuple[str, str, uuid.UUID]] = field(default_factory=set)


_request_state: ContextVar[_RequestAuditState | None] = ContextVar(
    "access_audit_request_state", default=None
)


def note_access_denied(
    *,
    actor_id: uuid.UUID,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID,
) -> None:
    """Record that this request was refused a row that exists but is out of scope.

    Call it immediately before raising the usual not-found error. It changes
    nothing about the response: the event is written only if the request ends
    in a 404, and only by :class:`AccessAuditMiddleware`. Outside an HTTP
    request (workflow nodes, CLI) it does nothing. A later note in the same
    request replaces an earlier one, so an outer, more specific check (a
    document whose encounter is out of scope) wins over the inner one.
    """

    state = _request_state.get()
    if state is not None:
        state.denial = _NotedDenial(actor_id, action.value, entity_type, entity_id)


def claim_read(action: str, entity_type: str, entity_id: uuid.UUID) -> bool:
    """True the first time this request records this read; False for a repeat."""

    state = _request_state.get()
    if state is None:
        return True
    key = (action, entity_type, entity_id)
    if key in state.reads:
        return False
    state.reads.add(key)
    return True


def current_correlation_id() -> str | None:
    """The request's correlation id, when it is a well-formed UUID."""

    state = _request_state.get()
    return state.correlation_id if state is not None else None


def safe_access_metadata(metadata: Mapping[str, object] | None) -> dict[str, object]:
    """Validate access-audit metadata against the allow-list.

    Raises ``ValueError`` for an unknown key or a value that is not a bounded
    identifier, count, flag or short list of names - a programming error, so it
    fails loudly instead of silently writing whatever it was given.
    """

    result: dict[str, object] = {}
    for key, value in (metadata or {}).items():
        if key not in ACCESS_METADATA_KEYS:
            raise ValueError(f"{key!r} is not an access-audit metadata field")
        if isinstance(value, bool | int):
            pass
        elif isinstance(value, str):
            if len(value) > _MAX_TEXT_VALUE:
                raise ValueError(f"access-audit metadata {key!r} is too long")
        elif isinstance(value, list):
            if not all(isinstance(item, str) and len(item) <= _MAX_LIST_ITEM for item in value):
                raise ValueError(f"access-audit metadata {key!r} must be a list of short names")
        else:
            raise ValueError(f"access-audit metadata {key!r} has an unsupported type")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class DenialEvent:
    actor_id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID
    metadata: dict[str, object]
    correlation_id: str | None


class _ResponseObserver:
    """Capture the status, and the small JSON body of a 403, as it is sent."""

    def __init__(self) -> None:
        self.status: int | None = None
        self._body = bytearray()

    def observe(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.status = int(message["status"])
        elif message["type"] == "http.response.body" and self.status == 403:
            room = _MAX_ERROR_BODY - len(self._body)
            if room > 0:
                self._body.extend(bytes(message.get("body", b""))[:room])

    def error_code(self) -> str | None:
        try:
            body = json.loads(bytes(self._body))
        except ValueError:
            return None
        code = body.get("error_code") if isinstance(body, dict) else None
        return code if isinstance(code, str) and _ERROR_CODE.fullmatch(code) else None


class AccessAuditMiddleware:
    """Opens the per-request audit scope and records 403/404 denials.

    Pure ASGI (not ``BaseHTTPMiddleware``) so streaming downloads pass through
    untouched. Registered innermost, so it only sees responses produced by a
    routed endpoint - never traffic or payload-size rejections.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = _RequestAuditState(correlation_id=_safe_correlation_id(scope))
        observer = _ResponseObserver()

        async def observed_send(message: Message) -> None:
            observer.observe(message)
            await send(message)

        token = _request_state.set(state)
        try:
            await self.app(scope, receive, observed_send)
        finally:
            _request_state.reset(token)

        if observer.status not in _DENIAL_STATUSES:
            return
        try:
            denial = build_denial_event(scope, state, observer.status, observer.error_code())
            if denial is not None:
                await run_in_threadpool(persist_denial, denial)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # The response is already sent; nothing here may surface to it.
            _log_write_failure(exc, state.correlation_id)


def build_denial_event(
    scope: Scope,
    state: _RequestAuditState,
    status: int,
    error_code: str | None,
) -> DenialEvent | None:
    """Turn a finished 403/404 into the one denial event it deserves, if any."""

    route = _route_template(scope)
    if route is None:
        return None
    method = _method(scope)
    if status == 404:
        noted = state.denial
        if noted is None:
            return None  # a genuinely missing row: nothing was refused
        return DenialEvent(
            actor_id=noted.actor_id,
            action=noted.action,
            entity_type=noted.entity_type,
            entity_id=noted.entity_id,
            metadata={
                "reason": "out_of_scope",
                "http_status": 404,
                "method": method,
                "route": route,
            },
            correlation_id=state.correlation_id,
        )

    actor_id = _bearer_subject(scope)
    if actor_id is None:
        # Every role check runs after authentication; a 403 without a valid
        # token is an authentication outcome, which this module does not own.
        return None
    entity_type, entity_id = _route_target(scope, route, method)
    metadata: dict[str, object] = {
        "reason": "permission_denied",
        "http_status": 403,
        "method": method,
        "route": route,
    }
    if error_code is not None:
        metadata["error_code"] = error_code
    return DenialEvent(
        actor_id=actor_id,
        action=AuditAction.ACCESS_PERMISSION_DENIED.value,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata=metadata,
        correlation_id=state.correlation_id,
    )


def persist_denial(event: DenialEvent) -> None:
    """Write one denial event in its own transaction; never raise."""

    # Looked up per call: the test harness rebinds ``SessionLocal`` to its
    # SAVEPOINT connection, exactly as it does for workflow nodes.
    from app.db import session as db_session
    from app.services.audit_service import AuditService

    try:
        with db_session.SessionLocal() as session:
            AuditService(session).record(
                actor_id=event.actor_id,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                outcome=AuditOutcome.FAILURE,
                metadata=safe_access_metadata(event.metadata),
                correlation_id=event.correlation_id,
            )
            session.commit()
    except Exception as exc:  # pylint: disable=broad-exception-caught
        _log_write_failure(exc, event.correlation_id)


def _log_write_failure(exc: Exception, correlation_id: str | None) -> None:
    logger.warning(
        "Access-denial audit event could not be written",
        extra={
            "event": "audit.denial_write_failed",
            "error_type": type(exc).__name__,
            "correlation_id": correlation_id or "unknown",
        },
    )


def _safe_correlation_id(scope: Scope) -> str | None:
    state = scope.get("state")
    value = state.get("correlation_id") if isinstance(state, Mapping) else None
    if not isinstance(value, str):
        return None
    try:
        return str(uuid.UUID(value))
    except ValueError:
        # The mutation audit trail stores the request's correlation id as given,
        # so access events must too or they cannot be joined to the request.
        # Only a short opaque token is kept: never free text in immutable rows.
        return value if _SAFE_CORRELATION.fullmatch(value) else None


def _route_template(scope: Scope) -> str | None:
    path = getattr(scope.get("route"), "path", None)
    return path[:_MAX_TEXT_VALUE] if isinstance(path, str) and path else None


def _method(scope: Scope) -> str:
    method = str(scope.get("method", "")).upper()
    return method if method in _METHODS else "OTHER"


def _bearer_subject(scope: Scope) -> uuid.UUID | None:
    authorization = Headers(scope=scope).get("authorization", "")
    if not authorization.lower().startswith("bearer "):
        return None
    try:
        return decode_access_token(authorization[7:], settings=get_settings()).sub
    except PyJWTError:
        return None


def _route_target(scope: Scope, route: str, method: str) -> tuple[str, uuid.UUID]:
    """The most specific ``/<collection>/{id}`` the route names, else the route."""

    params = scope.get("path_params") or {}
    segments = route.strip("/").split("/")
    for index in range(len(segments) - 1, 0, -1):
        segment = segments[index]
        if not (segment.startswith("{") and segment.endswith("}")):
            continue
        entity_type = _COLLECTION_ENTITY_TYPES.get(segments[index - 1])
        if entity_type is None:
            continue
        try:
            entity_id = uuid.UUID(str(params.get(segment[1:-1].split(":", 1)[0])))
        except ValueError:
            continue
        return entity_type, entity_id
    return ROUTE_ENTITY_TYPE, route_entity_id(method, route)
