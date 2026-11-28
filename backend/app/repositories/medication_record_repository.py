"""Data-access operations for the ``MedicationRecord`` entity.

Ordering is deliberately ``created_at DESC, id DESC`` — a medication history is
read newest-first, and the trailing ``id`` makes the order total so pagination
can never return the same row twice across pages.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import MedicationStatus
from app.models.medication_record import MedicationRecord


class MedicationRecordRepository:
    """Repository for ``MedicationRecord`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, record_id: uuid.UUID) -> MedicationRecord | None:
        return self._session.get(MedicationRecord, record_id)

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        name: str,
        strength: str | None,
        dose: str | None,
        route: str | None,
        frequency: str | None,
        indication: str | None,
        status: MedicationStatus,
        start_date: date | None,
        end_date: date | None,
        prescribed_by_id: uuid.UUID | None,
        notes: str | None,
        created_by_id: uuid.UUID,
    ) -> MedicationRecord:
        record = MedicationRecord(
            patient_id=patient_id,
            encounter_id=encounter_id,
            name=name,
            strength=strength,
            dose=dose,
            route=route,
            frequency=frequency,
            indication=indication,
            status=status,
            start_date=start_date,
            end_date=end_date,
            prescribed_by_id=prescribed_by_id,
            notes=notes,
            created_by_id=created_by_id,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def update(self, record: MedicationRecord, changes: dict[str, Any]) -> MedicationRecord:
        """Apply a partial change set to an existing record.

        ``changes`` must already have been filtered to writable fields by the
        service; this method trusts its caller and does not re-validate.
        """

        for field, value in changes.items():
            setattr(record, field, value)
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        patient_id: uuid.UUID | None = None,
        status: MedicationStatus | None = None,
    ) -> tuple[list[MedicationRecord], int]:
        statement = select(MedicationRecord)
        count_statement = select(func.count()).select_from(MedicationRecord)

        if patient_id is not None:
            statement = statement.where(MedicationRecord.patient_id == patient_id)
            count_statement = count_statement.where(MedicationRecord.patient_id == patient_id)
        if status is not None:
            statement = statement.where(MedicationRecord.status == status)
            count_statement = count_statement.where(MedicationRecord.status == status)

        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(MedicationRecord.created_at.desc(), MedicationRecord.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total
