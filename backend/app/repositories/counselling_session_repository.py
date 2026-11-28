"""Data-access operations for the ``CounsellingSession`` entity.

Ordering is ``session_date DESC, id DESC``: the history is read newest-first,
and the trailing ``id`` makes the order total so pagination can never return
the same row twice across pages.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.counselling_session import CounsellingSession
from app.models.enums import CounsellingCategory


class CounsellingSessionRepository:
    """Repository for ``CounsellingSession`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, session_id: uuid.UUID) -> CounsellingSession | None:
        return self._session.get(CounsellingSession, session_id)

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        topic: str,
        category: CounsellingCategory,
        session_format: str,
        session_date: datetime,
        duration_minutes: int | None,
        counsellor_id: uuid.UUID,
        summary: str,
        understanding: str,
        materials_provided: str | None,
        follow_up_required: bool,
        follow_up_notes: str | None,
        recorded_by_id: uuid.UUID,
    ) -> CounsellingSession:
        counselling_session = CounsellingSession(
            patient_id=patient_id,
            encounter_id=encounter_id,
            topic=topic,
            category=category,
            format=session_format,
            session_date=session_date,
            duration_minutes=duration_minutes,
            counsellor_id=counsellor_id,
            summary=summary,
            understanding=understanding,
            materials_provided=materials_provided,
            follow_up_required=follow_up_required,
            follow_up_notes=follow_up_notes,
            recorded_by_id=recorded_by_id,
        )
        self._session.add(counselling_session)
        self._session.flush()
        self._session.refresh(counselling_session)
        return counselling_session

    def update(self, record: CounsellingSession, changes: dict[str, Any]) -> CounsellingSession:
        """Apply a partial change set to an existing session.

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
        category: CounsellingCategory | None = None,
    ) -> tuple[list[CounsellingSession], int]:
        statement = select(CounsellingSession)
        count_statement = select(func.count()).select_from(CounsellingSession)

        if patient_id is not None:
            statement = statement.where(CounsellingSession.patient_id == patient_id)
            count_statement = count_statement.where(CounsellingSession.patient_id == patient_id)
        if category is not None:
            statement = statement.where(CounsellingSession.category == category)
            count_statement = count_statement.where(CounsellingSession.category == category)

        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(CounsellingSession.session_date.desc(), CounsellingSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total
