"""ASGI ingress limits with validated JWT subjects and explicit proxy trust.

Login attempts are charged to two buckets (AUD-009). Both use the login limit
(``TRAFFIC_LOGIN_PER_MINUTE``):

* ``ip:<client>``: the client address. ``X-Forwarded-For`` is used only when
  the direct socket peer is in ``TRAFFIC_TRUSTED_PROXIES``, for example the
  Next.js server that relays browser logins. The chain is read right to
  left, stopping at the first untrusted hop. Otherwise every request through
  the proxy shares the proxy's address and one person's failed logins
  throttle everyone.
* ``account:<username>``: the submitted username, lowercased like the account
  lookup. Spreading guesses for one account across many addresses does not
  bypass the limit, and failures for one account never use up another
  account's budget.

The client bucket is charged first. A request it rejects never reaches the
account bucket. The username is read with Starlette's own form parser, the
parser FastAPI uses, so repeated fields resolve to the same (last) value the
endpoint sees. The body is then replayed unchanged to the application.
Bodies that cannot be read this way share one ``account:?`` bucket. These are
oversized, non-form or malformed bodies, or bodies without a username.
Browser and BFF logins never land there.
"""

from __future__ import annotations

import ipaddress

from jwt import PyJWTError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.traffic import (
    TrafficControls,
    TrafficRejected,
    TrafficUnavailable,
    get_traffic_controls,
    provider_actor,
)
from app.security.jwt import decode_access_token

LOGIN_PATH = "/api/v1/auth/login"
# Login forms are a few hundred bytes. Larger bodies are not parsed here.
LOGIN_ACCOUNT_SCAN_BYTES = 16_384
UNREADABLE_ACCOUNT = "?"


def _ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """Parse one address, folding IPv4-mapped IPv6 (``::ffff:a.b.c.d``) to IPv4."""
    address = ipaddress.ip_address(value.strip())
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def client_address(peer: str, forwarded: str, trusted: list[str]) -> str:
    """Walk XFF from the trusted socket inward; malformed chains use the peer.

    Forwarded entries are used only while the current hop is a trusted proxy,
    so entries a client prepends to the chain are never believed unless every
    hop to their right is trusted.
    """
    try:
        address = _ip(peer)
        networks = [ipaddress.ip_network(value) for value in trusted]
        if not any(address in network for network in networks) or len(forwarded) > 2048:
            return str(address)
        chain = forwarded.split(",") if forwarded else []
        if len(chain) > 20:
            return str(address)
        parsed = [_ip(value) for value in chain]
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


def login_account(username: object) -> str:
    """Bucket key for a submitted login name, matching the case-insensitive lookup."""
    if not isinstance(username, str):
        return UNREADABLE_ACCOUNT
    return username.strip().lower() or UNREADABLE_ACCOUNT


async def _buffer_login_body(receive: Receive) -> tuple[list[Message], bytes | None]:
    """Read the request messages up to the scan limit.

    Returns the messages read (to replay) and the complete body, or ``None``
    when the body exceeded the limit or the client disconnected.
    """
    messages: list[Message] = []
    size = 0
    while True:
        message = await receive()
        messages.append(message)
        if message["type"] != "http.request":
            return messages, None
        size += len(message.get("body", b""))
        if size > LOGIN_ACCOUNT_SCAN_BYTES:
            return messages, None
        if not message.get("more_body", False):
            return messages, b"".join(m.get("body", b"") for m in messages)


async def _submitted_account(scope: Scope, body: bytes | None) -> str:
    if body is None:
        return UNREADABLE_ACCOUNT
    delivered = False

    async def single_body() -> Message:
        nonlocal delivered
        if delivered:
            return {"type": "http.disconnect"}
        delivered = True
        return {"type": "http.request", "body": body, "more_body": False}

    try:
        form = await Request(scope, single_body).form()
    # Starlette raises HTTPException/MultiPartException for bad forms, and
    # FastAPI turns any other body-parsing failure into a 400. A parser error
    # here only selects the shared bucket; it never fails the request.
    except Exception:  # pylint: disable=broad-exception-caught
        return UNREADABLE_ACCOUNT
    try:
        return login_account(form.get("username"))
    finally:
        await form.close()


def _replaying(messages: list[Message], receive: Receive) -> Receive:
    pending = list(messages)

    async def replay() -> Message:
        if pending:
            return pending.pop(0)
        return await receive()

    return replay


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
                # Several header lines form one comma-separated list (RFC 9110).
                address = client_address(
                    peer[0],
                    ",".join(request.headers.getlist("x-forwarded-for")),
                    settings.traffic_trusted_proxies,
                )
                subject = "ip:" + address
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
                login = path.rstrip("/") == LOGIN_PATH
                if login:
                    # A valid bearer token cannot bypass the login client quota.
                    await run_in_threadpool(controls.inbound, "ip:" + address, login=True, ai=False)
                    messages, body = await _buffer_login_body(receive)
                    receive = _replaying(messages, receive)
                    account = await _submitted_account(scope, body)
                    await run_in_threadpool(
                        controls.inbound, "account:" + account, login=True, ai=False
                    )
                else:
                    await run_in_threadpool(
                        controls.inbound,
                        subject,
                        login=False,
                        ai=ai_operation(path, scope["method"]),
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
