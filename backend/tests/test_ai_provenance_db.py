"""AUD-051 on PostgreSQL: stored AI artefacts keep their full provenance, immutably."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from app.llm.types import GenerationProvenance
from app.models.document_revision import DocumentRevision
from app.models.enums import EncounterStatus, UserRole
from app.repositories.pre_visit_summary_repository import PreVisitSummaryRepository
from app.services.document_revision_service import DocumentRevisionService
from tests.raw_factories import make_encounter, make_patient, make_user

PROMPT_SHA = "a" * 64


def _encounter(session):  # type: ignore[no-untyped-def]
    doctor = make_user(session, role=UserRole.DOCTOR)
    patient = make_patient(session, created_by_id=doctor.id)
    encounter = make_encounter(
        session,
        patient_id=patient.id,
        assigned_doctor_id=doctor.id,
        created_by_id=doctor.id,
        status=EncounterStatus.IN_PROGRESS,
    )
    return doctor, patient, encounter


def test_a_saved_revision_keeps_provider_model_version_and_prompt_hash(
    raw_session_factory,
) -> None:
    session = raw_session_factory()
    _doctor, _patient, encounter = _encounter(session)
    revision = DocumentRevisionService(session).persist_generated_draft(
        workflow_id=uuid.uuid4(),
        encounter_id=encounter.id,
        generation_attempt=0,
        draft={
            "content": "Subjective: Fever.",
            "document_type": "soap_note",
            "sections": [],
            "prompt_version": "documentation_draft.v3",
            "llm_model": "claude-opus-5-5",
            "llm_provider": "anthropic",
            "prompt_sha256": PROMPT_SHA,
        },
    )
    session.commit()
    revision_id = revision.id
    session.close()

    verify = raw_session_factory()
    try:
        stored = verify.get(DocumentRevision, revision_id)
        assert stored is not None
        assert (stored.llm_provider, stored.llm_model, stored.prompt_version) == (
            "anthropic",
            "claude-opus-5-5",
            "documentation_draft.v3",
        )
        assert stored.prompt_sha256 == PROMPT_SHA
    finally:
        verify.close()


@pytest.mark.parametrize("column", ["llm_provider", "prompt_sha256"])
def test_revision_provenance_is_immutable(raw_session_factory, column: str) -> None:
    session = raw_session_factory()
    _doctor, _patient, encounter = _encounter(session)
    revision = DocumentRevision(
        workflow_id=uuid.uuid4(),
        encounter_id=encounter.id,
        version_number=1,
        generation_attempt=0,
        content="draft",
        structured_payload={},
        llm_provider="anthropic",
        prompt_sha256=PROMPT_SHA,
    )
    session.add(revision)
    session.commit()
    revision_id = revision.id
    session.close()

    mutate = raw_session_factory()
    try:
        with pytest.raises(Exception, match="immutable"):
            mutate.execute(
                text(f"UPDATE document_revisions SET {column} = 'tampered' WHERE id = :id"),
                {"id": revision_id},
            )
            mutate.commit()
    finally:
        mutate.rollback()
        mutate.close()


def test_a_pre_visit_summary_row_records_its_provenance(raw_session_factory) -> None:
    session = raw_session_factory()
    doctor, patient, encounter = _encounter(session)
    record = PreVisitSummaryRepository(session).create(
        patient_id=patient.id,
        encounter_id=encounter.id,
        version=1,
        generation_status="generated",
        payload={},
        provenance=GenerationProvenance(
            provider="anthropic",
            model="claude-opus-5-5",
            prompt_version="pre_visit_summary.v2",
            prompt_sha256=PROMPT_SHA,
        ),
        assertion_lexicon_version="1.2.0",
        correlation_id=None,
        created_by_id=doctor.id,
    )
    session.commit()

    assert (record.llm_provider, record.llm_model, record.prompt_sha256) == (
        "anthropic",
        "claude-opus-5-5",
        PROMPT_SHA,
    )
    session.close()
