"""Request-scoped correlation id middleware.

Every request is tagged with a correlation id (reusing an inbound
``X-Correlation-ID`` header if the caller supplied one) so that error
responses and server-side logs for the same request can be tied together
without any sensitive information leaving the process.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from app.core.observability import error_category, record_operation, trace_scope

CORRELATION_ID_HEADER = "X-Correlation-ID"


async def correlation_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    correlation_id = request.headers.get(CORRELATION_ID_HEADER) or str(uuid.uuid4())
    request.state.correlation_id = correlation_id

    with trace_scope(correlation_id=correlation_id, request_correlation_id=correlation_id):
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
            record_operation(
                "api.request",
                outcome,
                category,
                (time.perf_counter() - started) * 1000,
                details={
                    "route": getattr(request.scope.get("route"), "path", "unmatched"),
                    "method": request.method
                    if request.method
                    in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
                    else "OTHER",
                    "http_status": status_code,
                },
            )
