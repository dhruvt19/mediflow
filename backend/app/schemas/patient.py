"""Patient API schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

#: The recorded sex vocabulary. Input is normalized to it; responses publish it.
Sex = Literal["male", "female", "other", "unspecified"]
_ALLOWED_SEX_VALUES = frozenset(get_args(Sex))


def normalize_sex(value: str) -> str:
    """The recorded sex value, normalized to the published vocabulary."""
    normalized = value.strip().lower()
    if normalized not in _ALLOWED_SEX_VALUES:
        raise ValueError(f"sex must be one of {sorted(_ALLOWED_SEX_VALUES)}.")
    return normalized


def validate_birth_date(value: date) -> date:
    if value > date.today():
        raise ValueError("date_of_birth cannot be in the future.")
    return value


class PatientCreate(BaseModel):
    """Payload for registering a new patient."""

    first_name: str = Field(min_length=1, max_length=255)
    last_name: str = Field(min_length=1, max_length=255)
    date_of_birth: date
    sex: str
    phone_number: str = Field(min_length=3, max_length=30)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)

    @field_validator("sex")
    @classmethod
    def _validate_sex(cls, value: str) -> str:
        return normalize_sex(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date) -> date:
        return validate_birth_date(value)


class PatientUpdate(BaseModel):
    """Partial update of a patient's demographic/contact information (AUD-045).

    Only the fields the caller sends change: an omitted field is left alone,
    an explicit ``null`` clears an optional field (email, address), and the
    required fields can never be cleared. ``version`` is the version the edit
    was made against (AUD-050); a stale one is a 409.
    """

    version: int = Field(ge=1)
    first_name: str | None = Field(default=None, min_length=1, max_length=255)
    last_name: str | None = Field(default=None, min_length=1, max_length=255)
    date_of_birth: date | None = None
    sex: str | None = None
    phone_number: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=500)

    @field_validator("sex")
    @classmethod
    def _validate_sex(cls, value: str | None) -> str | None:
        return None if value is None else normalize_sex(value)

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date | None) -> date | None:
        return None if value is None else validate_birth_date(value)

    def populated_fields(self) -> dict[str, Any]:
        """Only the fields the caller actually sent (never ``version``)."""

        return self.model_dump(exclude_unset=True, exclude={"version"})


class PatientPublic(BaseModel):
    """Public representation of a patient."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    #: Stored values are normalized on write, so the vocabulary is published (AUD-031).
    sex: Sex
    phone_number: str
    email: EmailStr | None
    address: str | None
    version: int
    created_at: datetime
    updated_at: datetime


class PatientName(BaseModel):
    """Just enough to label a row: never contact details (AUD-044)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    first_name: str
    last_name: str


class PatientNameList(BaseModel):
    items: list[PatientName]
