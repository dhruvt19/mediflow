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
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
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


#: How long a stored attempt (and its response body) is kept (AUD-040).
DEFAULT_RETENTION = timedelta(hours=24)


def purge_expired_idempotency_keys(
    session: Session, *, retention: timedelta = DEFAULT_RETENTION
) -> int:
    """Delete every attempt older than ``retention``; returns the row count.

    Run periodically (``python -m app.jobs.purge_idempotency_keys``): stored
    response bodies can contain patient data and must not be kept forever.
    """

    deleted = IdempotencyKeyRepository(session).purge_older_than(datetime.now(UTC) - retention)
    session.commit()
    return deleted


class IdempotencyService:
    """Wraps a mutating operation with idempotency-key enforcement."""

    def __init__(
        self,
        session: Session,
        *,
        caller_id: uuid.UUID | None = None,
        retention: timedelta = DEFAULT_RETENTION,
    ) -> None:
        """``caller_id`` scopes every key to the authenticated user (AUD-040).

        HTTP routes get this service from ``get_idempotency_service``, which
        always supplies the request's user, so no route can forget the scope.
        """

        self._session = session
        self._repository = IdempotencyKeyRepository(session)
        self._caller_id = caller_id
        self._retention = retention

    @observed("database.transaction")
    def run(
        self,
        *,
        idempotency_key: str | None,
        endpoint: str,
        request_fingerprint: str,
        operation: Callable[[], tuple[int, dict[str, Any]]],
        authorize: Callable[[], object] | None = None,
    ) -> tuple[int, dict[str, Any]]:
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

        placeholder = None
        for may_retry in (True, False):
            try:
                placeholder = self._repository.create_placeholder(
                    idempotency_key=idempotency_key,
                    endpoint=endpoint,
                    request_fingerprint=request_fingerprint,
                    caller_id=self._caller_id,
                )
                break
            except IntegrityError:
                self._session.rollback()
                if authorize is not None:
                    authorize()
                # A reservation past the retention window no longer counts
                # (AUD-040): drop it and reserve afresh, once. Checked only on
                # a collision, so the normal path issues no extra statement.
                if may_retry and self._discard_expired_reservation(
                    idempotency_key=idempotency_key, endpoint=endpoint
                ):
                    continue
                return self._resolve_existing(
                    idempotency_key=idempotency_key,
                    endpoint=endpoint,
                    request_fingerprint=request_fingerprint,
                )
        assert placeholder is not None  # the loop either reserved or returned

        status_code, body = operation()
        self._repository.store_response(placeholder, status_code=status_code, body=body)
        self._session.commit()
        return status_code, body

    def stored_response(
        self,
        *,
        idempotency_key: str | None,
        endpoint: str,
        request_fingerprint: str,
        authorize: Callable[[], object] | None = None,
    ) -> tuple[int, dict[str, Any]] | None:
        """The stored response for a replayed request, without reserving anything.

        Lets a route that prepares expensive work outside the transaction
        (AUD-026) answer a retry from the record instead of redoing the work.
        ``None`` means "not a known replay": the caller goes on to ``run``,
        which still makes the authoritative decision under the unique key.
        A key reused for a different request, or one still in flight, raises
        the same errors ``run`` would.
        """

        if idempotency_key is None:
            return None
        if authorize is not None:
            authorize()
        existing = self._repository.get(
            idempotency_key=idempotency_key, endpoint=endpoint, caller_id=self._caller_id
        )
        if existing is None:
            return None
        cutoff = datetime.now(UTC) - self._retention
        created_at = getattr(existing, "created_at", None)
        if created_at is not None and created_at < cutoff:
            return None  # past retention: ``run`` discards it and starts afresh
        return self._resolve_existing(
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            request_fingerprint=request_fingerprint,
        )

    def _discard_expired_reservation(self, *, idempotency_key: str, endpoint: str) -> bool:
        """Delete this caller's reservation of the key if it is past retention."""

        deleted = self._repository.delete_expired_key(
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            caller_id=self._caller_id,
            cutoff=datetime.now(UTC) - self._retention,
        )
        if not deleted:
            return False
        self._session.commit()
        return True

    def _resolve_existing(
        self, *, idempotency_key: str, endpoint: str, request_fingerprint: str
    ) -> tuple[int, dict[str, Any]]:
        existing = self._repository.get(
            idempotency_key=idempotency_key, endpoint=endpoint, caller_id=self._caller_id
        )
        if existing is None:
            # The concurrent inserter's transaction rolled back for an
            # unrelated reason after winning the race — safe to say "retry".
            raise IdempotencyKeyReplayInProgressError()
        if existing.request_fingerprint != request_fingerprint:
            raise IdempotencyKeyReusedError()
        if existing.response_status_code is None or existing.response_body is None:
            raise IdempotencyKeyReplayInProgressError()
        return existing.response_status_code, existing.response_body
