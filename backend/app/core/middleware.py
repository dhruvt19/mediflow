"""Request-scoped correlation id middleware.

Every request is tagged with a correlation id so that error responses and
server-side logs for the same request can be tied together without any
sensitive information leaving the process.

An inbound ``X-Correlation-ID`` is reused only when it is a short opaque token
(AUD-016). Anything else - free text such as a patient name, log-injection
characters, or a value longer than the 64-character correlation columns - is
replaced by a server-generated UUID, so it never reaches logs or audit rows and
can no longer turn a request into an HTTP 500.
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from starlette.requests import Request
from starlette.responses import Response

from app.core.observability import (
    error_category,
    http_metrics,
    record_operation,
    trace_scope,
)
from app.core.tracing import extract_parent

CORRELATION_ID_HEADER = "X-Correlation-ID"
_tracer = trace.get_tracer("mediflow.http")
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
# Matches every correlation column (String(64)); a UUID is 36 characters.
SAFE_CORRELATION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")


def inbound_correlation_id(supplied: str | None) -> str:
    """The caller's correlation id when it is a safe opaque token, else a new UUID."""
    if supplied and SAFE_CORRELATION_ID.fullmatch(supplied):
        return supplied
    return str(uuid.uuid4())


def route_template(scope: Mapping[str, Any]) -> str:
    """The matched route as a template, e.g. ``/api/v1/patients/{patient_id}``.

    Built from the request path by replacing every whole segment that is a
    path-parameter value with ``{name}``, so router prefixes are kept while
    ids never become metric labels or span names. ``unmatched`` when no route
    matched (404s), so arbitrary paths cannot create new series.
    """
    if scope.get("route") is None:
        return "unmatched"
    params = {str(value): name for name, value in (scope.get("path_params") or {}).items()}
    segments = [
        f"{{{params[segment]}}}" if segment in params else segment
        for segment in str(scope.get("path", "")).split("/")
    ]
    return "/".join(segments)[:200] or "/"


async def correlation_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    correlation_id = inbound_correlation_id(request.headers.get(CORRELATION_ID_HEADER))
    request.state.correlation_id = correlation_id

    method = request.method if request.method in _METHODS else "OTHER"
    with (
        trace_scope(correlation_id=correlation_id, request_correlation_id=correlation_id),
        _tracer.start_as_current_span(
            f"HTTP {method}",
            context=extract_parent(dict(request.headers)),
            kind=SpanKind.SERVER,
            # Never copy exception messages into the span (they can hold PHI).
            record_exception=False,
            set_status_on_exception=False,
        ) as span,
    ):
        span.set_attribute("http.request.method", method)
        span.set_attribute("mediflow.correlation_id", correlation_id)
        started = time.perf_counter()
        category = "none"
        outcome = "success"
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            if response.status_code >= 400:
                outcome = "failure"
                category = getattr(request.state, "error_category", "internal")
                if category == "internal":
                    category = {
                        401: "authorization",
                        403: "authorization",
                        404: "not_found",
                        409: "state_conflict",
                        422: "validation",
                    }.get(response.status_code, "internal")
            response.headers[CORRELATION_ID_HEADER] = correlation_id
            return response
        except Exception as exc:
            outcome, category = "failure", error_category(exc)
            raise
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            route = route_template(request.scope)
            # The route template, never the raw path: ids and queries are not labels.
            span.update_name(f"{method} {route}")
            span.set_attribute("http.route", route)
            span.set_attribute("http.response.status_code", status_code)
            if status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            http_metrics.record(method, route, status_code, elapsed_ms)
            record_operation(
                "api.request",
                outcome,
                category,
                elapsed_ms,
                details={"route": route, "method": method, "http_status": status_code},
            )
