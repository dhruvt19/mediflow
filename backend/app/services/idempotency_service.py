"""Idempotency enforcement for mutating endpoints.

Design (Phase 2 spec Section 18): the DB-level UNIQUE constraint on
``(idempotency_key, endpoint)`` is the actual guarantee — at most one
concurrent request can successfully INSERT the placeholder row for a given
key/endpoint pair. Everything in :meth:`IdempotencyService.run` beyond that
INSERT is just turning the resulting constraint outcome into a clean HTTP
response for whichever request "lost" the race:

  * Fresh key -> placeholder reserved, ``operation`` runs, response stored,
    single transaction committed.
  * Key already used AND a response is stored -> return that stored
    response verbatim (the operation is *not* re-run).
  * Key already used but no response stored yet -> a concurrent request for
    the same key is still in flight; return 409 and let the client retry.
  * Key reused with a different request payload -> 409 (prevents a caller
    from silently getting someone else's cached result).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import IdempotencyKeyReplayInProgressError, IdempotencyKeyReusedError
from app.core.observability import observed
from app.repositories.idempotency_key_repository import IdempotencyKeyRepository


def compute_request_fingerprint(payload: Any) -> str:
    """A stable hash of a JSON-serializable request payload, used to detect
    a key being reused for a materially different request."""

    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class IdempotencyService:
    """Wraps a mutating operation with idempotency-key enforcement."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repository = IdempotencyKeyRepository(session)

    @observed("database.transaction")
    def run(
        self,
        *,
        idempotency_key: str | None,
        endpoint: str,
        request_fingerprint: str,
        operation: Callable[[], tuple[int, dict]],
        authorize: Callable[[], object] | None = None,
    ) -> tuple[int, dict]:
        """Run ``operation`` at most once for this (key, endpoint) pair.

        ``operation`` must perform the domain mutation (and its audit
        event, via the same session) and return ``(status_code, body)``
        WITHOUT committing — this method owns the commit so the placeholder
        reservation, the domain mutation, and the stored response are one
        atomic unit.

        If ``idempotency_key`` is ``None``, idempotency is not requested for
        this call: ``operation`` runs directly and this method still owns
        the commit.
        """

        # HTTP callers must provide a read-only authorization check. Recheck
        # after a uniqueness collision because rollback expires session state.
        if authorize is not None:
            authorize()

        if idempotency_key is None:
            status_code, body = operation()
            self._session.commit()
            return status_code, body

        try:
            placeholder = self._repository.create_placeholder(
                idempotency_key=idempotency_key,
                endpoint=endpoint,
                request_fingerprint=request_fingerprint,
            )
        except IntegrityError:
            self._session.rollback()
            if authorize is not None:
                authorize()
            return self._resolve_existing(
                idempotency_key=idempotency_key,
                endpoint=endpoint,
                request_fingerprint=request_fingerprint,
            )

        status_code, body = operation()
        self._repository.store_response(placeholder, status_code=status_code, body=body)
        self._session.commit()
        return status_code, body

    def _resolve_existing(
        self, *, idempotency_key: str, endpoint: str, request_fingerprint: str
    ) -> tuple[int, dict]:
        existing = self._repository.get(idempotency_key=idempotency_key, endpoint=endpoint)
        if existing is None:
            # The concurrent inserter's transaction rolled back for an
            # unrelated reason after winning the race — safe to say "retry".
            raise IdempotencyKeyReplayInProgressError()
        if existing.request_fingerprint != request_fingerprint:
            raise IdempotencyKeyReusedError()
        if existing.response_status_code is None or existing.response_body is None:
            raise IdempotencyKeyReplayInProgressError()
        return existing.response_status_code, existing.response_body
