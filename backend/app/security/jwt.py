"""JWT access token creation and validation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pydantic import BaseModel

from app.core.config import Settings
from app.models.enums import UserRole

_TOKEN_TYPE = "access"  # noqa: S105 - not a secret, just a claim value


class TokenPayload(BaseModel):
    """Decoded, validated JWT claims."""

    sub: uuid.UUID
    role: UserRole
    exp: datetime
    iat: datetime
    type: str = _TOKEN_TYPE


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: UserRole,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token for the given user."""

    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload = {
        "sub": str(user_id),
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": _TOKEN_TYPE,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, *, settings: Settings) -> TokenPayload:
    """Decode and validate a JWT access token.

    Raises:
        jwt.PyJWTError: for any malformed, expired, or invalid-signature
            token. Callers (the auth dependency) are responsible for
            translating this into the appropriate HTTP error.
    """

    raw_payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    return TokenPayload(
        sub=raw_payload["sub"],
        role=raw_payload["role"],
        iat=datetime.fromtimestamp(raw_payload["iat"], tz=UTC),
        exp=datetime.fromtimestamp(raw_payload["exp"], tz=UTC),
        type=raw_payload.get("type", _TOKEN_TYPE),
    )
