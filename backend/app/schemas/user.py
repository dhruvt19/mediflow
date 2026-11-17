"""User-related API schemas.

``UserPublic`` is the only representation of a user ever returned by the
API — the ORM model (and its ``password_hash`` column) is never serialized
directly.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic_core import PydanticCustomError

from app.models.enums import UserRole
from app.security.password import (
    PASSWORD_MAX_BYTES,
    PASSWORD_MIN_CHARACTERS,
    PasswordPolicyError,
    encode_password,
)


class UserCreate(BaseModel):
    """Payload for creating a new user account."""

    model_config = ConfigDict(hide_input_in_errors=True)

    email: EmailStr
    password: str = Field(
        min_length=PASSWORD_MIN_CHARACTERS,
        repr=False,
        description=(
            f"At least {PASSWORD_MIN_CHARACTERS} characters and at most "
            f"{PASSWORD_MAX_BYTES} bytes when UTF-8 encoded."
        ),
    )
    full_name: str = Field(min_length=1, max_length=255)
    role: UserRole

    @field_validator("password")
    @classmethod
    def _password_fits_hash_input(cls, value: str) -> str:
        try:
            encode_password(value)
        except PasswordPolicyError as exc:
            raise PydanticCustomError("password_policy", str(exc)) from None
        return value


class UserPublic(BaseModel):
    """Public representation of a user — never includes the password hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
