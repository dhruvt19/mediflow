"""Persistence for revoked access tokens (AUD-041)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.revoked_access_token import RevokedAccessToken


class RevokedTokenRepository:
    """Record and query revoked token ids."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def is_revoked(self, jti: str) -> bool:
        return bool(self._session.scalar(select(exists().where(RevokedAccessToken.jti == jti))))

    def revoke(self, *, jti: str, user_id: uuid.UUID, expires_at: datetime) -> None:
        """Record a revocation; revoking the same token twice is a no-op."""

        statement = (
            insert(RevokedAccessToken)
            .values(jti=jti, user_id=user_id, expires_at=expires_at)
            .on_conflict_do_nothing(index_elements=[RevokedAccessToken.jti])
        )
        self._session.execute(statement)

    def purge_expired(self, *, now: datetime) -> int:
        """Delete rows for tokens that have expired on their own."""

        result = self._session.execute(
            delete(RevokedAccessToken).where(RevokedAccessToken.expires_at < now)
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]
