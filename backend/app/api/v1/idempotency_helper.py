"""Shared helper that wires a mutating route handler through
``IdempotencyService`` so every Phase 2 mutation has one consistent commit
boundary — see ``app.services.idempotency_service`` and Phase 2 spec
Section 18.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi.responses import JSONResponse

from app.services.idempotency_service import IdempotencyService, compute_request_fingerprint


def run_idempotent(
    idempotency_service: IdempotencyService,
    *,
    idempotency_key: str | None,
    endpoint: str,
    payload: dict,
    operation: Callable[[], tuple[int, dict]],
    authorize: Callable[[], object],
) -> JSONResponse:
    """Run ``operation`` (a zero-arg callable returning ``(status_code,
    body)``) through the idempotency service and wrap the result in a
    ``JSONResponse`` with the intended status code.

    ``authorize`` is mandatory and read-only: access is checked before both
    reservation and replay, independently of mutation/state-transition logic."""

    status_code, body = idempotency_service.run(
        idempotency_key=idempotency_key,
        endpoint=endpoint,
        request_fingerprint=compute_request_fingerprint(payload),
        operation=operation,
        authorize=authorize,
    )
    return JSONResponse(status_code=status_code, content=body)
