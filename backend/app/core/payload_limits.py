"""Bound transport allocation: a global body limit, plus SEC-008 clinical/intake mutations."""

from __future__ import annotations

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.schemas.resource_budgets import MAX_CLINICAL_BODY_BYTES

_CLINICAL_PATH = re.compile(
    r"^/api/v1/(?:patient-intake(?:/|$)|clinical-documents(?:/|$)|"
    r"encounters/[^/]+/(?:clinical-documents|intake-records)(?:/|$))"
)
_UPLOAD_PATH = re.compile(r"^/api/v1/patients/[^/]+/files/?$")
MEBIBYTE = 1_048_576
DEFAULT_REQUEST_BODY_LIMIT = 5 * MEBIBYTE
# Multipart framing and the small form fields sent next to the file itself.
UPLOAD_OVERHEAD_BYTES = MEBIBYTE


def _too_large_response(scope: Scope) -> JSONResponse:
    return JSONResponse(
        status_code=413,
        content={
            "error_code": "payload_too_large",
            "message": "The request body exceeds the permitted size.",
            "correlation_id": scope.get("state", {}).get("correlation_id", "unknown"),
        },
    )


def _declared_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", ()):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


class RequestBodyLimitMiddleware:
    """A global request-body limit, applied before routing and authentication (AUD-019).

    Only clinical routes had a limit, so any other route read an unauthenticated
    body of any size before its dependencies ran. A declared ``Content-Length``
    over the limit is refused without reading the body; a chunked body is counted
    as it streams (never buffered here) and the request is cut off at the limit.
    File uploads get the configured file size plus multipart overhead.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        default_limit: int = DEFAULT_REQUEST_BODY_LIMIT,
        upload_limit: int | None = None,
    ) -> None:
        self.app = app
        self.default_limit = max(default_limit, MAX_CLINICAL_BODY_BYTES)
        self.upload_limit = max(upload_limit or 0, self.default_limit)

    def limit_for(self, scope: Scope) -> int:
        if scope.get("method") == "POST" and _UPLOAD_PATH.match(scope.get("path", "")):
            return self.upload_limit
        return self.default_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        declared = _declared_length(scope)
        if declared is not None and declared > limit:
            await _too_large_response(scope)(scope, receive, send)
            return

        received = 0
        exceeded = False
        started = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # The app sees the client go away and stops reading.
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if exceeded and not started:
                return  # the 413 below replaces whatever the app tried to send
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        # The app may fail in any way once its body is cut off; only then is the
        # error replaced by the 413 below. Every other error is re-raised.
        except Exception:  # pylint: disable=broad-exception-caught
            if not (exceeded and not started):
                raise
        if exceeded and not started:
            await _too_large_response(scope)(scope, receive, send)


class ClinicalPayloadLimitMiddleware:
    """Count actual bytes before routing/dependencies, including chunked bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] not in ("POST", "PUT", "PATCH")
            or not _CLINICAL_PATH.match(scope["path"])
        ):
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_CLINICAL_BODY_BYTES:
                response = JSONResponse(
                    status_code=413,
                    content={
                        "error_code": "payload_too_large",
                        "message": "The request exceeds the permitted clinical payload size.",
                        "correlation_id": scope.get("state", {}).get("correlation_id", "unknown"),
                    },
                )
                await response(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        consumed = False

        async def bounded_receive() -> Message:
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
