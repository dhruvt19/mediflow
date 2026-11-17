"""ASGI ingress limits with validated JWT subjects and explicit proxy trust."""

from __future__ import annotations

import ipaddress

from jwt import PyJWTError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.traffic import (
    TrafficControls,
    TrafficRejected,
    TrafficUnavailable,
    get_traffic_controls,
    provider_actor,
)
from app.security.jwt import decode_access_token


def client_address(peer: str, forwarded: str, trusted: list[str]) -> str:
    """Walk XFF from the trusted socket inward; malformed chains use the peer."""
    try:
        address = ipaddress.ip_address(peer)
        networks = [ipaddress.ip_network(value) for value in trusted]
        if not any(address in network for network in networks) or len(forwarded) > 2048:
            return str(address)
        chain = forwarded.split(",") if forwarded else []
        if len(chain) > 20:
            return str(address)
        parsed = [ipaddress.ip_address(value.strip()) for value in chain]
        for candidate in reversed(parsed):
            if not any(address in network for network in networks):
                break
            address = candidate
        return str(address)
    except ValueError:
        return peer


def ai_operation(path: str, method: str) -> bool:
    """Conservative route groups: read requests never generate AI work."""
    return method == "POST" and any(
        path == f"/api/v1/{group}" or path.startswith(f"/api/v1/{group}/")
        for group in ("workflows", "pre-visit-summaries", "clinical-proposals", "patient-intake")
    )


class TrafficLimitMiddleware:
    def __init__(self, app: ASGIApp, controls: TrafficControls | None = None) -> None:
        self.app = app
        self.controls = controls

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or path in {"/api/v1/health", "/api/v1/ready"}
            or scope.get("method") == "OPTIONS"
        ):
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        token = None
        try:
            controls = self.controls or await run_in_threadpool(get_traffic_controls)
            if controls is not None:
                settings = controls.settings
                peer = scope.get("client") or ("unknown", 0)
                subject = "ip:" + client_address(
                    peer[0],
                    request.headers.get("x-forwarded-for", ""),
                    settings.traffic_trusted_proxies,
                )
                authorization = request.headers.get("authorization", "")
                actor = "operator"
                # Invalid JWTs never supply a quota identity or become an actor.
                if authorization.lower().startswith("bearer "):
                    try:
                        payload = decode_access_token(authorization[7:], settings=settings)
                        subject = "user:" + str(payload.sub)
                        actor = subject
                    except PyJWTError:
                        pass  # Endpoint authentication remains authoritative.
                login = path.rstrip("/") == "/api/v1/auth/login"
                if login:
                    # A valid bearer token cannot bypass the login IP quota.
                    subject = "ip:" + client_address(
                        peer[0],
                        request.headers.get("x-forwarded-for", ""),
                        settings.traffic_trusted_proxies,
                    )
                await run_in_threadpool(
                    controls.inbound, subject, login=login, ai=ai_operation(path, scope["method"])
                )
                token = provider_actor.set(actor)
            await self.app(scope, receive, send)
        except (TrafficRejected, TrafficUnavailable) as exc:
            response = JSONResponse(
                {
                    "error_code": exc.error_code,
                    "message": exc.message,
                    "correlation_id": getattr(request.state, "correlation_id", "unavailable"),
                    "details": None,
                },
                status_code=exc.status_code,
                headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
        finally:
            if token is not None:
                provider_actor.reset(token)
