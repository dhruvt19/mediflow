"""Data-access operations for the ``IntakeRecord`` entity."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import IntakeValidationStatus
from app.models.intake_record import IntakeRecord


class IntakeRecordRepository:
    """Repository for ``IntakeRecord`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, intake_id: uuid.UUID) -> IntakeRecord | None:
        return self._session.get(IntakeRecord, intake_id)

    def get_by_id_for_encounter(
        self, intake_id: uuid.UUID, encounter_id: uuid.UUID
    ) -> IntakeRecord | None:
        """Query-scoped lookup: the intake must belong to ``encounter_id``.

        Returns ``None`` both when the row does not exist and when it
        exists but is attached to a different encounter — callers must not
        treat those as distinguishable authorization signals.
        """

        statement = select(IntakeRecord).where(
            IntakeRecord.id == intake_id, IntakeRecord.encounter_id == encounter_id
        )
        return self._session.execute(statement).scalar_one_or_none()

    def create(
        self,
        *,
        encounter_id: uuid.UUID,
        structured_fields: dict[str, Any],
        validation_status: IntakeValidationStatus,
        recorded_by_id: uuid.UUID,
    ) -> IntakeRecord:
        record = IntakeRecord(
            encounter_id=encounter_id,
            structured_fields=structured_fields,
            validation_status=validation_status,
            recorded_by_id=recorded_by_id,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def update(
        self,
        record: IntakeRecord,
        *,
        structured_fields: dict[str, Any],
        validation_status: IntakeValidationStatus,
    ) -> IntakeRecord:
        record.structured_fields = structured_fields
        record.validation_status = validation_status
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def latest_for_encounters(
        self, encounter_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, IntakeRecord]:
        """The newest intake record of each encounter, in one query (AUD-044).

        ``DISTINCT ON`` keeps the first row per encounter of the
        newest-first ordering - the same record ``list_for_encounter(limit=1)``
        returned, without one round trip per encounter.
        """

        if not encounter_ids:
            return {}
        statement = (
            select(IntakeRecord)
            .where(IntakeRecord.encounter_id.in_(encounter_ids))
            .order_by(
                IntakeRecord.encounter_id,
                IntakeRecord.created_at.desc(),
                IntakeRecord.id.desc(),
            )
            .distinct(IntakeRecord.encounter_id)
        )
        return {row.encounter_id: row for row in self._session.execute(statement).scalars()}

    def list_for_encounter(
        self, encounter_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[IntakeRecord], int]:
        statement = select(IntakeRecord).where(IntakeRecord.encounter_id == encounter_id)
        count_statement = (
            select(func.count())
            .select_from(IntakeRecord)
            .where(IntakeRecord.encounter_id == encounter_id)
        )
        total = self._session.execute(count_statement).scalar_one()
        statement = statement.order_by(IntakeRecord.created_at.desc()).limit(limit).offset(offset)
        items = list(self._session.execute(statement).scalars().all())
        return items, total
