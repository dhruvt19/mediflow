"""User-related API schemas.

``UserPublic`` is the only representation of a user ever returned by the
API — the ORM model (and its ``password_hash`` column) is never serialized
directly.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from app.models.enums import UserRole
from app.security.password import (
    PASSWORD_MAX_BYTES,
    PASSWORD_MIN_CHARACTERS,
    PasswordPolicyError,
    check_new_password,
)


class UserCreate(BaseModel):
    """Payload for creating a new user account.

    The password is a NEW password, so the full strength policy applies
    (``app.security.password.check_new_password``). Login does not use this
    schema and never applies that policy.
    """

    model_config = ConfigDict(hide_input_in_errors=True)

    email: EmailStr
    password: str = Field(
        min_length=PASSWORD_MIN_CHARACTERS,
        repr=False,
        description=(
            f"At least {PASSWORD_MIN_CHARACTERS} characters and at most "
            f"{PASSWORD_MAX_BYTES} bytes when UTF-8 encoded, with at least one "
            "letter and one digit. Common passwords and passwords containing "
            "the email address's name are rejected."
        ),
    )
    full_name: str = Field(min_length=1, max_length=255)
    role: UserRole

    @field_validator("password")
    @classmethod
    def _password_meets_new_password_policy(cls, value: str, info: ValidationInfo) -> str:
        # ``email`` is declared first, so it is present here when it is valid.
        email = info.data.get("email")
        try:
            check_new_password(value, email=email if isinstance(email, str) else None)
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
