"""Server-side revocation list for access tokens (AUD-041).

Access tokens are short-lived signed JWTs, so a token cannot be "deleted":
logging out used to clear the browser cookie while the token itself stayed
valid until it expired. A revoked token's ``jti`` is recorded here and the
auth dependency refuses it on every request. A row is only needed until the
token would have expired anyway, so expired rows are purged.

Revoking *every* session of a user (``logout-all``, a deactivated account) is
done by bumping ``users.token_version`` instead, which needs no rows here.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RevokedAccessToken(Base):
    """One access token that must no longer be accepted."""

    __tablename__ = "revoked_access_tokens"

    #: The token's ``jti`` claim (32 hex characters as issued).
    jti: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revoked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: When the token expires on its own; the row may be purged after this.
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
