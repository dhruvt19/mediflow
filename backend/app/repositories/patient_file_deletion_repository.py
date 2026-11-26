"""Data access for ``PatientFileDeletion`` jobs (Stage 3, finding A10)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import PatientFileDeletionState
from app.models.patient_file import PatientFile
from app.models.patient_file_deletion import PatientFileDeletion


class PatientFileDeletionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def enqueue(
        self,
        *,
        patient_file_id: uuid.UUID,
        patient_id: uuid.UUID,
        stored_filename: str,
        size_bytes: int,
        sha256: str,
        requested_by_id: uuid.UUID,
    ) -> PatientFileDeletion:
        job = PatientFileDeletion(
            id=uuid.uuid4(),
            patient_file_id=patient_file_id,
            patient_id=patient_id,
            stored_filename=stored_filename,
            size_bytes=size_bytes,
            sha256=sha256,
            requested_by_id=requested_by_id,
            state=PatientFileDeletionState.PENDING,
            attempts=0,
        )
        self._session.add(job)
        self._session.flush()
        return job

    def get(self, job_id: uuid.UUID) -> PatientFileDeletion | None:
        return self._session.get(PatientFileDeletion, job_id)

    def claim(
        self, job_id: uuid.UUID, *, states: tuple[PatientFileDeletionState, ...]
    ) -> PatientFileDeletion | None:
        """Lock one job for processing; ``None`` if absent, done, or held by another worker."""
        return self._session.execute(
            select(PatientFileDeletion)
            .where(PatientFileDeletion.id == job_id, PatientFileDeletion.state.in_(states))
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

    def pending_ids(self, *, limit: int) -> list[uuid.UUID]:
        return list(
            self._session.execute(
                select(PatientFileDeletion.id)
                .where(PatientFileDeletion.state == PatientFileDeletionState.PENDING)
                .order_by(PatientFileDeletion.created_at, PatientFileDeletion.id)
                .limit(limit)
            ).scalars()
        )

    def list_paginated(
        self, *, limit: int, offset: int, state: PatientFileDeletionState | None = None
    ) -> tuple[list[PatientFileDeletion], int]:
        statement = select(PatientFileDeletion)
        count_statement = select(func.count()).select_from(PatientFileDeletion)
        if state is not None:
            statement = statement.where(PatientFileDeletion.state == state)
            count_statement = count_statement.where(PatientFileDeletion.state == state)
        total = self._session.execute(count_statement).scalar_one()
        items = list(
            self._session.execute(
                statement.order_by(
                    PatientFileDeletion.created_at.desc(), PatientFileDeletion.id.desc()
                )
                .limit(limit)
                .offset(offset)
            ).scalars()
        )
        return items, total

    def object_is_referenced(self, stored_filename: str) -> bool:
        """True if a surviving catalogue row still describes the object."""
        return (
            self._session.execute(
                select(PatientFile.id).where(PatientFile.stored_filename == stored_filename)
            ).first()
            is not None
        )

    def protected_names(self, names: list[str]) -> set[str]:
        """Names a catalogue row or an unfinished deletion job still accounts for."""
        if not names:
            return set()
        rows = set(
            self._session.execute(
                select(PatientFile.stored_filename).where(PatientFile.stored_filename.in_(names))
            ).scalars()
        )
        jobs = set(
            self._session.execute(
                select(PatientFileDeletion.stored_filename).where(
                    PatientFileDeletion.stored_filename.in_(names),
                    PatientFileDeletion.state != PatientFileDeletionState.COMPLETED,
                )
            ).scalars()
        )
        return rows | jobs
