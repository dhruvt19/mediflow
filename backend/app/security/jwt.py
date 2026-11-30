"""JWT access token creation and validation.

Every token carries (AUD-041):

* ``iss`` / ``aud`` - who issued it and for whom; both are verified, so a token
  signed with the same key for another service is refused;
* ``jti`` - a unique id, so one session can be revoked server-side (logout);
* ``ver`` - the user's ``token_version`` at issue time, so every session of a
  user can be revoked at once by bumping that version.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal, Self

import jwt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from app.core.config import Settings
from app.models.enums import UserRole

_TOKEN_TYPE = "access"  # noqa: S105 - not a secret, just a claim value
_REQUIRED_CLAIMS = ["sub", "role", "iat", "exp", "type", "iss", "aud", "jti", "ver"]


class TokenPayload(BaseModel):
    """Decoded, validated JWT claims."""

    model_config = ConfigDict(frozen=True)

    sub: uuid.UUID
    role: UserRole
    exp: datetime
    iat: datetime
    type: Literal["access"]
    jti: str = Field(pattern=r"^[0-9a-f]{32}$")
    ver: int = Field(ge=0)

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

    @field_validator("ver", mode="before")
    @classmethod
    def _validate_version(cls, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):  # bool is an int subclass
            raise ValueError("Invalid token claims")
        return value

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
    token_version: int = 0,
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
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "jti": uuid.uuid4().hex,
        "ver": token_version,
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
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": _REQUIRED_CLAIMS},
        )
        if "nbf" in raw_payload:
            _numeric_date(raw_payload["nbf"])
        return TokenPayload.model_validate(raw_payload)
    except (jwt.PyJWTError, ValidationError, TypeError, ValueError, OverflowError):
        # The installed JWT library can raise TypeError/OverflowError when it
        # parses untrusted NumericDates. Normalize only token parsing failures;
        # never expose raw claims through chained validation exceptions.
        raise jwt.InvalidTokenError("Invalid authentication token.") from None
