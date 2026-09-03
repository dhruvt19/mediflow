"""Patient API schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_ALLOWED_SEX_VALUES = {"male", "female", "other", "unspecified"}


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
        normalized = value.strip().lower()
        if normalized not in _ALLOWED_SEX_VALUES:
            raise ValueError(f"sex must be one of {sorted(_ALLOWED_SEX_VALUES)}.")
        return normalized

    @field_validator("date_of_birth")
    @classmethod
    def _validate_date_of_birth(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("date_of_birth cannot be in the future.")
        return value


class PatientUpdate(PatientCreate):
    """Payload for updating a patient's demographic/contact information."""


class PatientPublic(BaseModel):
    """Public representation of a patient."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    sex: str
    phone_number: str
    email: EmailStr | None
    address: str | None
    created_at: datetime
    updated_at: datetime
