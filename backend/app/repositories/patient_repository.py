"""Data-access operations for the ``Patient`` entity."""

from __future__ import annotations

import uuid
from datetime import date
from typing import NamedTuple

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.patient import Patient


class PatientDemographicRow(NamedTuple):
    """Column-restricted patient projection used by Records Retrieval."""

    id: uuid.UUID
    first_name: str
    last_name: str
    date_of_birth: date
    sex: str


class PatientRepository:
    """Repository for ``Patient`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, patient_id: uuid.UUID) -> Patient | None:
        return self._session.get(Patient, patient_id)

    def get_demographic_by_id(self, patient_id: uuid.UUID) -> PatientDemographicRow | None:
        """Load only the demographic columns Records Retrieval is allowed
        to surface. Contact details and administrative fields stay in the
        database and never enter the retrieval result.
        """

        statement = select(
            Patient.id,
            Patient.first_name,
            Patient.last_name,
            Patient.date_of_birth,
            Patient.sex,
        ).where(Patient.id == patient_id)
        row = self._session.execute(statement).one_or_none()
        if row is None:
            return None
        return PatientDemographicRow(
            id=row.id,
            first_name=row.first_name,
            last_name=row.last_name,
            date_of_birth=row.date_of_birth,
            sex=row.sex,
        )

    def create(
        self,
        *,
        first_name: str,
        last_name: str,
        date_of_birth: date,
        sex: str,
        phone_number: str,
        email: str | None,
        address: str | None,
        created_by_id: uuid.UUID,
    ) -> Patient:
        patient = Patient(
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            sex=sex,
            phone_number=phone_number,
            email=email,
            address=address,
            created_by_id=created_by_id,
        )
        self._session.add(patient)
        self._session.flush()
        self._session.refresh(patient)
        return patient

    def update(self, patient: Patient, **fields: object) -> Patient:
        for key, value in fields.items():
            if value is not None:
                setattr(patient, key, value)
        self._session.add(patient)
        self._session.flush()
        self._session.refresh(patient)
        return patient

    def list_paginated(
        self, *, limit: int, offset: int, search: str | None = None
    ) -> tuple[list[Patient], int]:
        """Return a page of patients ordered by last name, plus the total
        matching count (for building pagination metadata)."""

        statement = select(Patient)
        count_statement = select(func.count()).select_from(Patient)

        if search:
            like_pattern = f"%{search.lower()}%"
            search_filter = or_(
                func.lower(Patient.first_name).like(like_pattern),
                func.lower(Patient.last_name).like(like_pattern),
            )
            statement = statement.where(search_filter)
            count_statement = count_statement.where(search_filter)

        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(Patient.last_name, Patient.first_name).limit(limit).offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total
