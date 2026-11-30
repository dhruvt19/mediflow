"""Data-access operations for the ``PatientIntakeSession`` entity."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.results import affected_rows
from app.models.patient_intake_session import PatientIntakeSession


class PatientIntakeSessionRepository:
    """Repository for ``PatientIntakeSession`` persistence operations.

    Writes are version-guarded (optimistic concurrency, P1-5). ``update``
    returns ``False`` rather than raising so the caller can translate the
    conflict into the project's typed 409 error.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, session_id: uuid.UUID) -> PatientIntakeSession | None:
        return self._session.get(PatientIntakeSession, session_id)

    def latest_id_for_encounter(
        self, encounter_id: uuid.UUID, *, patient_id: uuid.UUID
    ) -> uuid.UUID | None:
        """The newest interview attached to ``encounter_id`` for ``patient_id``, if any."""
        return self._session.scalars(
            select(PatientIntakeSession.id)
            .where(
                PatientIntakeSession.encounter_id == encounter_id,
                PatientIntakeSession.patient_id == patient_id,
            )
            .order_by(PatientIntakeSession.created_at.desc())
            .limit(1)
        ).first()

    def create(
        self,
        *,
        status: str,
        state: dict[str, Any],
        created_by_id: uuid.UUID,
        patient_id: uuid.UUID | None = None,
        encounter_id: uuid.UUID | None = None,
        correlation_id: str | None = None,
    ) -> PatientIntakeSession:
        record = PatientIntakeSession(
            patient_id=patient_id,
            encounter_id=encounter_id,
            status=status,
            state=state,
            created_by_id=created_by_id,
            correlation_id=correlation_id,
            version=1,
        )
        self._session.add(record)
        self._session.flush()
        self._session.refresh(record)
        return record

    def update(
        self,
        record: PatientIntakeSession,
        *,
        expected_version: int,
        status: str | None = None,
        state: dict[str, Any] | None = None,
        patient_id: uuid.UUID | None = None,
        encounter_id: uuid.UUID | None = None,
    ) -> bool:
        """Apply a mutation iff ``record`` still carries ``expected_version``.

        Returns ``True`` when the row was updated, ``False`` when a concurrent
        request already advanced the version. The version is incremented
        atomically in the same statement, exactly like
        ``ClinicalDocumentRepository.apply_transition``.
        """

        values: dict[str, object] = {"version": PatientIntakeSession.version + 1}
        if status is not None:
            values["status"] = status
        if state is not None:
            values["state"] = state
        if patient_id is not None:
            values["patient_id"] = patient_id
        if encounter_id is not None:
            values["encounter_id"] = encounter_id

        statement = (
            update(PatientIntakeSession)
            .where(
                PatientIntakeSession.id == record.id,
                PatientIntakeSession.version == expected_version,
            )
            .values(**values)
        )
        result = self._session.execute(statement)
        self._session.flush()
        return affected_rows(result) == 1
