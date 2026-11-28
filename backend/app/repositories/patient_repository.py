"""Data-access operations for the ``Patient`` entity."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.core.identity_normalization import (
    SQL_EMAIL,
    SQL_LAST_NAME,
    SQL_PHONE,
    canonical_identity_key,
    identity_lock_key,
)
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

    def acquire_identity_lock(
        self, *, last_name: str | None, date_of_birth: date | None, phone_number: str | None
    ) -> None:
        """Serialize registration of one identity tuple within this transaction.

        Takes a PostgreSQL *transaction-scoped* advisory lock
        (``pg_advisory_xact_lock``), so it is released automatically on commit
        or rollback and can never leak. The key derives from the same identity
        tuple the matcher uses to decide "the same person", so two concurrent
        registrations of one person contend on one lock.

        Callers must acquire it *before* the duplicate check in the
        check-then-act registration path (P0-3).
        """

        key = canonical_identity_key(
            last_name=last_name,
            date_of_birth=date_of_birth,
            phone_number=phone_number,
        )
        self._session.execute(select(func.pg_advisory_xact_lock(identity_lock_key(key))))

    def find_identity_candidates(
        self,
        *,
        last_name: str,
        date_of_birth: date | None,
        phone_number: str,
        email: str,
    ) -> list[Patient]:
        """Patients that share at least one identifying attribute.

        Deliberately over-inclusive: the matcher decides what a match means.
        The normalization is rendered directly from the canonical templates in
        :mod:`app.core.identity_normalization` (via :func:`literal_column`), so
        this query cannot drift from the Python canonicalizers - they are the
        same policy, and ``tests/test_identity_normalization.py`` asserts the
        two agree over a matrix of equivalent spellings.
        """

        conditions = []
        if phone_number:
            conditions.append(
                literal_column(SQL_PHONE.format(column="patients.phone_number")) == phone_number
            )
        if email:
            conditions.append(literal_column(SQL_EMAIL.format(column="patients.email")) == email)
        if last_name and date_of_birth is not None:
            conditions.append(
                (literal_column(SQL_LAST_NAME.format(column="patients.last_name")) == last_name)
                & (Patient.date_of_birth == date_of_birth)
            )
        if not conditions:
            return []
        statement = select(Patient).where(or_(*conditions)).order_by(Patient.last_name).limit(25)
        return list(self._session.execute(statement).scalars().all())

    def find_confirmed_identity_candidates(
        self,
        *,
        last_name: str,
        date_of_birth: date | None,
        phone_number: str,
        email: str,
    ) -> list[Patient]:
        """Return up to two confirmed identities, independently of UI candidate limits.

        Registration needs to distinguish no match, one match and ambiguity.
        Apply both demographic and strong-identifier predicates before limiting;
        unrelated household-phone matches must not hide an existing identity.
        """
        if not last_name or date_of_birth is None:
            return []
        strong = []
        if phone_number:
            strong.append(
                literal_column(SQL_PHONE.format(column="patients.phone_number")) == phone_number
            )
        if email:
            strong.append(literal_column(SQL_EMAIL.format(column="patients.email")) == email)
        if not strong:
            return []
        statement = (
            select(Patient)
            .where(
                literal_column(SQL_LAST_NAME.format(column="patients.last_name")) == last_name,
                Patient.date_of_birth == date_of_birth,
                or_(*strong),
            )
            .order_by(Patient.id)
            .limit(2)
        )
        return list(self._session.execute(statement).scalars().all())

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

    def update(self, patient: Patient, changes: dict[str, Any]) -> Patient:
        """Apply exactly the given changes; ``None`` clears an optional field."""

        for key, value in changes.items():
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
