"""Data-access operations for the ``PatientFile`` entity.

This repository owns the *catalogue* only. The bytes live behind
``FileStorage``; a row is created and removed in the same service method that
stores and deletes the corresponding object, so the two never drift apart.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import PatientFileCategory
from app.models.patient_file import PatientFile


class PatientFileRepository:
    """Repository for ``PatientFile`` persistence operations."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, file_id: uuid.UUID) -> PatientFile | None:
        return self._session.get(PatientFile, file_id)

    def create(
        self,
        *,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        category: PatientFileCategory,
        original_filename: str,
        stored_filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        description: str | None,
        uploaded_by_id: uuid.UUID,
    ) -> PatientFile:
        patient_file = PatientFile(
            patient_id=patient_id,
            encounter_id=encounter_id,
            category=category,
            original_filename=original_filename,
            stored_filename=stored_filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            description=description,
            uploaded_by_id=uploaded_by_id,
        )
        self._session.add(patient_file)
        self._session.flush()
        self._session.refresh(patient_file)
        return patient_file

    def delete(self, patient_file: PatientFile) -> None:
        self._session.delete(patient_file)
        self._session.flush()

    def list_paginated(
        self,
        *,
        limit: int,
        offset: int,
        patient_id: uuid.UUID | None = None,
        category: PatientFileCategory | None = None,
    ) -> tuple[list[PatientFile], int]:
        statement = select(PatientFile)
        count_statement = select(func.count()).select_from(PatientFile)

        if patient_id is not None:
            statement = statement.where(PatientFile.patient_id == patient_id)
            count_statement = count_statement.where(PatientFile.patient_id == patient_id)
        if category is not None:
            statement = statement.where(PatientFile.category == category)
            count_statement = count_statement.where(PatientFile.category == category)

        total = self._session.execute(count_statement).scalar_one()
        statement = (
            statement.order_by(PatientFile.created_at.desc(), PatientFile.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._session.execute(statement).scalars().all())
        return items, total
