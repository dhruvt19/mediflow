"""Document revision immutability and uniqueness."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models.document_revision import DocumentRevision
from app.models.enums import EncounterStatus, UserRole
from tests.raw_factories import make_encounter, make_patient, make_user


def test_revision_content_cannot_be_updated(raw_session_factory) -> None:
    session = raw_session_factory()
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    encounter = make_encounter(
        session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    revision = DocumentRevision(
        workflow_id=uuid.uuid4(),
        encounter_id=encounter.id,
        version_number=1,
        generation_attempt=0,
        content="original draft",
        structured_payload={"document_type": "soap_note"},
    )
    session.add(revision)
    session.commit()
    revision_id = revision.id
    session.close()

    mutate = raw_session_factory()
    try:
        with pytest.raises(Exception, match="immutable"):
            mutate.execute(
                text("UPDATE document_revisions SET content = :content WHERE id = :id"),
                {"content": "tampered", "id": revision_id},
            )
            mutate.commit()
    finally:
        mutate.rollback()
        mutate.close()

    verify = raw_session_factory()
    try:
        stored = verify.get(DocumentRevision, revision_id)
        assert stored is not None
        assert stored.content == "original draft"
    finally:
        verify.close()


def test_duplicate_generation_attempt_is_rejected(raw_session_factory) -> None:
    session = raw_session_factory()
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    encounter = make_encounter(
        session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    workflow_id = uuid.uuid4()
    session.add(
        DocumentRevision(
            workflow_id=workflow_id,
            encounter_id=encounter.id,
            version_number=1,
            generation_attempt=0,
            content="draft-a",
            structured_payload={},
        )
    )
    session.commit()
    session.add(
        DocumentRevision(
            workflow_id=workflow_id,
            encounter_id=encounter.id,
            version_number=2,
            generation_attempt=0,
            content="draft-b",
            structured_payload={},
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.close()
