"""Data-access operations for the ``IdempotencyKey`` entity.

See ``app.models.idempotency_key`` for why the UNIQUE constraint (not this
repository's application code) is what actually guarantees idempotency
under concurrency.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.idempotency_key import IdempotencyKey


class IdempotencyKeyRepository:
    """Repository for ``IdempotencyKey`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, *, idempotency_key: str, endpoint: str) -> IdempotencyKey | None:
        statement = select(IdempotencyKey).where(
            IdempotencyKey.idempotency_key == idempotency_key,
            IdempotencyKey.endpoint == endpoint,
        )
        return self._session.execute(statement).scalar_one_or_none()

    def create_placeholder(
        self, *, idempotency_key: str, endpoint: str, request_fingerprint: str
    ) -> IdempotencyKey:
        """Insert the placeholder row that reserves this key for this
        endpoint. Relies on the caller to ``flush()``/handle the resulting
        ``IntegrityError`` if a concurrent request already reserved it."""

        record = IdempotencyKey(
            idempotency_key=idempotency_key,
            endpoint=endpoint,
            request_fingerprint=request_fingerprint,
        )
        self._session.add(record)
        self._session.flush()
        return record

    def store_response(
        self, record: IdempotencyKey, *, status_code: int, body: dict
    ) -> IdempotencyKey:
        record.response_status_code = status_code
        record.response_body = body
        self._session.add(record)
        self._session.flush()
        return record
