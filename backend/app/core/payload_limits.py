"""Bound transport allocation only for SEC-008 clinical/intake mutations."""

from __future__ import annotations

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.schemas.resource_budgets import MAX_CLINICAL_BODY_BYTES

_CLINICAL_PATH = re.compile(
    r"^/api/v1/(?:patient-intake(?:/|$)|clinical-documents(?:/|$)|"
    r"encounters/[^/]+/(?:clinical-documents|intake-records)(?:/|$))"
)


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
