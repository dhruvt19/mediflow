"""JWT access token creation and validation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, Self

import jwt
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from app.core.config import Settings
from app.models.enums import UserRole

_TOKEN_TYPE = "access"  # noqa: S105 - not a secret, just a claim value


class TokenPayload(BaseModel):
    """Decoded, validated JWT claims."""

    model_config = ConfigDict(frozen=True)

    sub: uuid.UUID
    role: UserRole
    exp: datetime
    iat: datetime
    type: Literal["access"]

    @field_validator("sub", mode="before")
    @classmethod
    def _validate_subject(cls, value: object) -> uuid.UUID:
        if not isinstance(value, str):
            raise ValueError("Invalid token claims")
        return uuid.UUID(value)

    @field_validator("role", mode="before")
    @classmethod
    def _validate_role(cls, value: object) -> UserRole:
        if not isinstance(value, str):
            raise ValueError("Invalid token claims")
        return UserRole(value)

    @field_validator("iat", "exp", mode="before")
    @classmethod
    def _validate_numeric_date(cls, value: object) -> datetime:
        return _numeric_date(value)

    @model_validator(mode="after")
    def _validate_lifetime(self) -> Self:
        if self.iat >= self.exp:
            raise ValueError("Invalid token claims")
        return self


def _numeric_date(value: object) -> datetime:
    """Require the integer NumericDate emitted by our issuer, without coercion."""
    if type(value) is not int:
        raise ValueError("Invalid token claims")
    try:
        return datetime.fromtimestamp(value, tz=UTC)
    except (ValueError, OverflowError, OSError):
        raise ValueError("Invalid token claims") from None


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

    if not isinstance(token, str) or not token:
        raise jwt.InvalidTokenError("Invalid authentication token.")
    try:
        raw_payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "role", "iat", "exp", "type"]},
        )
        if "nbf" in raw_payload:
            _numeric_date(raw_payload["nbf"])
        return TokenPayload.model_validate(raw_payload)
    except (jwt.PyJWTError, ValidationError, TypeError, ValueError, OverflowError):
        # The installed JWT library can raise TypeError/OverflowError when it
        # parses untrusted NumericDates. Normalize only token parsing failures;
        # never expose raw claims through chained validation exceptions.
        raise jwt.InvalidTokenError("Invalid authentication token.") from None
