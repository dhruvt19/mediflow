"""Data-access operations for the ``IdempotencyKey`` entity.

See ``app.models.idempotency_key`` for why the UNIQUE constraint (not this
repository's application code) is what actually guarantees idempotency
under concurrency.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.idempotency_key import IdempotencyKey


class IdempotencyKeyRepository:
    """Repository for ``IdempotencyKey`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(
        self, *, idempotency_key: str, endpoint: str, caller_id: uuid.UUID | None
    ) -> IdempotencyKey | None:
        statement = select(IdempotencyKey).where(
            IdempotencyKey.idempotency_key == idempotency_key,
            IdempotencyKey.endpoint == endpoint,
            IdempotencyKey.caller_id.is_(None)
            if caller_id is None
            else IdempotencyKey.caller_id == caller_id,
        )
        return self._session.execute(statement).scalar_one_or_none()

    def delete_expired_key(
        self,
        *,
        idempotency_key: str,
        endpoint: str,
        caller_id: uuid.UUID | None,
        cutoff: datetime,
    ) -> int:
        """Drop this caller's reservation of the key if it is past retention.

        Returns the number of rows deleted (0 or 1). Lets a key be reused after
        the retention window even before the periodic purge has run, so the
        window is a guarantee, not a hint.
        """

        result = self._session.execute(
            delete(IdempotencyKey).where(
                IdempotencyKey.idempotency_key == idempotency_key,
                IdempotencyKey.endpoint == endpoint,
                IdempotencyKey.caller_id.is_(None)
                if caller_id is None
                else IdempotencyKey.caller_id == caller_id,
                IdempotencyKey.created_at < cutoff,
            )
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    def purge_older_than(self, cutoff: datetime) -> int:
        """Delete every stored attempt created before ``cutoff``."""

        result = self._session.execute(
            delete(IdempotencyKey).where(IdempotencyKey.created_at < cutoff)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]

    def create_placeholder(
        self,
        *,
        idempotency_key: str,
        endpoint: str,
        request_fingerprint: str,
        caller_id: uuid.UUID | None,
    ) -> IdempotencyKey:
        """Insert the placeholder row that reserves this key for this
        endpoint. Relies on the caller to ``flush()``/handle the resulting
        ``IntegrityError`` if a concurrent request already reserved it."""

        record = IdempotencyKey(
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            request_fingerprint=request_fingerprint,
            caller_id=caller_id,
        )
        self._session.add(record)
        self._session.flush()
        return record

    def store_response(
        self, record: IdempotencyKey, *, status_code: int, body: dict[str, Any]
    ) -> IdempotencyKey:
        record.response_status_code = status_code
        record.response_body = body
        self._session.add(record)
        self._session.flush()
        return record
