"""Phase 11C-4 tests: clinician decision workflow.

The invariants under test are the ones a bad implementation silently breaks:

* a decision is only possible from PROPOSED;
* a stale ``expected_version`` writes **nothing**;
* decision history is append-only at the database, not just in Python;
* the snapshot is what was shown, not what the row later became;
* an unauthorized clinician gets 404, indistinguishable from "no such proposal";
* an idempotent retry does not create a second decision;
* a failed decision leaves no partial state.

Uses ``db_session`` (rolled back) so no committed users/patients leak into
later tests - audit rows are append-only and reference ``users``.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ClinicalProposalDecisionNotAllowedError,
    ClinicalProposalNotFoundError,
    ConcurrentModificationError,
    InvalidProposalModificationError,
)
from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.models.audit_event import AuditEvent
from app.models.enums import UserRole
from app.models.proposal_decision import ProposalDecision
from app.models.user import User
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.repositories.proposal_decision_repository import ProposalDecisionRepository
from app.schemas.clinical_proposal import (
    InvalidProposalTransitionError,
    ProposalDecisionRequest,
    ProposalProvenance,
    ProposalStatus,
    require_transition,
)
from app.services.clinical_proposal_decision_service import ClinicalProposalDecisionService
from tests.raw_factories import make_encounter, make_patient, make_user

_PROVENANCE = ProposalProvenance(
    llm_provider="test",
    llm_model="test-model",
    prompt_version="clinical_proposal.v1",
    proposal_schema_version="clinical_proposal.v1",
    assertion_lexicon_version="1.1.0",
)


def _make_proposal(session: Session, *, created_by: User, patient=None):
    patient = patient or make_patient(session, created_by_id=created_by.id)
    repository = ClinicalProposalRepository(session)
    proposal = repository.create(
        patient_id=patient.id,
        encounter_id=None,
        kind="confirm_missing_information",
        action="Review whether the allergy history should be clarified.",
        rationale="Allergy history is not established in the record.",
        grounding_verdict=FactVerdict.SUPPORTED.value,
        grounding_reason=VerdictReason.ESTABLISHED.value,
        evidence=[],
        evidence_refs=["gap:allergies"],
        conflicts=[],
        information_gaps=[],
        proposer=_PROVENANCE.model_dump(mode="json"),
        correlation_id=None,
        created_by_id=created_by.id,
    )
    # Committed so a later ``rollback`` in a test cannot discard the fixture.
    session.commit()
    return repository, proposal


def _clinician_for(session: Session, proposal, admin: User) -> User:
    """A doctor caring for the proposal's patient: only clinicians decide (AUD-015)."""
    doctor = make_user(session, role=UserRole.DOCTOR)
    make_encounter(
        session,
        patient_id=proposal.patient_id,
        assigned_doctor_id=doctor.id,
        created_by_id=admin.id,
    )
    session.commit()
    return doctor


def _request(decision: ProposalStatus, **overrides) -> ProposalDecisionRequest:
    values = {
        "decision": decision,
        "expected_version": 1,
        "decision_reason": None,
        "modification": None,
    }
    values.update(overrides)
    return ProposalDecisionRequest(**values)


# --- lifecycle -------------------------------------------------------------


@pytest.mark.parametrize(
    "decision,extra",
    [
        (ProposalStatus.ACCEPTED, {}),
        (ProposalStatus.MODIFIED, {"modification": "Consider asking about duration."}),
        (ProposalStatus.REJECTED, {"decision_reason": "Already addressed today."}),
    ],
)
def test_proposed_may_be_decided(db_session: Session, admin_user: User, decision, extra) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    result = ClinicalProposalDecisionService(db_session).decide(
        proposal.id, _request(decision, **extra), current_user=clinician
    )

    assert result.proposal.status is decision
    assert result.decision.decision == decision.value
    assert result.proposal.version == 2


def test_terminal_proposals_cannot_be_redecided(db_session: Session, admin_user: User) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    service = ClinicalProposalDecisionService(db_session)
    service.decide(proposal.id, _request(ProposalStatus.ACCEPTED), current_user=clinician)

    with pytest.raises(InvalidProposalTransitionError):
        service.decide(
            proposal.id,
            _request(ProposalStatus.REJECTED, expected_version=2, decision_reason="later"),
            current_user=clinician,
        )


def test_transition_table_forbids_every_terminal_move() -> None:
    for source in (
        ProposalStatus.ACCEPTED,
        ProposalStatus.MODIFIED,
        ProposalStatus.REJECTED,
    ):
        for target in ProposalStatus:
            if source is target:
                continue
            with pytest.raises(InvalidProposalTransitionError):
                require_transition(source, target)


# --- validation ------------------------------------------------------------


def test_rejected_without_reason_fails() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(ProposalStatus.REJECTED)


def test_rejected_with_whitespace_reason_fails() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(ProposalStatus.REJECTED, decision_reason="   ")


def test_modified_without_modification_fails() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(ProposalStatus.MODIFIED)


def test_accepted_with_modification_fails() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _request(ProposalStatus.ACCEPTED, modification="something")


def test_modification_may_not_be_a_record_command(db_session: Session, admin_user: User) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    service = ClinicalProposalDecisionService(db_session)

    with pytest.raises(InvalidProposalModificationError):
        service.decide(
            proposal.id,
            _request(ProposalStatus.MODIFIED, modification="update patient record now"),
            current_user=clinician,
        )


# --- optimistic concurrency -------------------------------------------------


def test_stale_decision_is_rejected_and_writes_nothing(
    db_session: Session, admin_user: User
) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    service = ClinicalProposalDecisionService(db_session)
    service.decide(proposal.id, _request(ProposalStatus.ACCEPTED), current_user=clinician)

    with pytest.raises(ConcurrentModificationError):
        service.decide(
            proposal.id,
            _request(ProposalStatus.REJECTED, expected_version=1, decision_reason="stale attempt"),
            current_user=clinician,
        )

    decisions, total = ProposalDecisionRepository(db_session).list_for_proposal(
        proposal_id=proposal.id, limit=10, offset=0
    )
    assert total == 1, "a stale decision must not create a second event"
    assert decisions[0].decision == "accepted"


def test_decision_records_the_version_it_was_made_against(
    db_session: Session, admin_user: User
) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    result = ClinicalProposalDecisionService(db_session).decide(
        proposal.id, _request(ProposalStatus.ACCEPTED), current_user=clinician
    )
    assert result.decision.proposal_version == 1
    assert result.proposal.version == 2


# --- immutability -----------------------------------------------------------


def test_decision_history_is_append_only_at_the_database(
    db_session: Session, admin_user: User
) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    result = ClinicalProposalDecisionService(db_session).decide(
        proposal.id, _request(ProposalStatus.ACCEPTED), current_user=clinician
    )
    # Committed first: the rollback the UPDATE forces below must not discard
    # the very row the DELETE is meant to prove immutable.
    db_session.commit()
    decision_id = result.decision.id

    with pytest.raises(SQLAlchemyError, match="append-only"):
        db_session.execute(
            text("UPDATE proposal_decisions SET decision = 'rejected' WHERE id = :id"),
            {"id": decision_id},
        )
    db_session.rollback()

    with pytest.raises(SQLAlchemyError, match="append-only"):
        db_session.execute(
            text("DELETE FROM proposal_decisions WHERE id = :id"), {"id": decision_id}
        )
    db_session.rollback()


# --- snapshot ---------------------------------------------------------------


def test_snapshot_is_what_the_clinician_saw_not_what_it_became(
    db_session: Session, admin_user: User
) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    original_action = proposal.action
    result = ClinicalProposalDecisionService(db_session).decide(
        proposal.id, _request(ProposalStatus.ACCEPTED), current_user=clinician
    )

    # Move the living projection on, exactly as a later status change would.
    proposal.action = "Consider reviewing the medication list."
    db_session.add(proposal)
    db_session.flush()

    reread = ProposalDecisionRepository(db_session).get_for_version(
        proposal_id=proposal.id, proposal_version=1
    )
    assert reread is not None
    assert reread.proposal_snapshot["action"] == original_action
    assert reread.proposal_snapshot["action"] != proposal.action
    assert reread.proposal_snapshot["version"] == 1
    # The schema projection carries the same snapshot as a typed object.
    assert result.decision.proposal_snapshot.action == original_action


# --- authorization / IDOR ---------------------------------------------------


def test_unauthorized_doctor_gets_404_not_403(db_session: Session, admin_user: User) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    outsider = make_user(db_session, role=UserRole.DOCTOR)

    with pytest.raises(ClinicalProposalNotFoundError):
        ClinicalProposalDecisionService(db_session).decide(
            proposal.id, _request(ProposalStatus.ACCEPTED), current_user=outsider
        )


def test_an_administrator_may_read_but_not_decide(db_session: Session, admin_user: User) -> None:
    """AUD-015: an admin's decision used to return 200."""

    repository, proposal = _make_proposal(db_session, created_by=admin_user)
    service = ClinicalProposalDecisionService(db_session)

    assert service.get_proposal(proposal.id, current_user=admin_user).id == proposal.id
    with pytest.raises(ClinicalProposalDecisionNotAllowedError):
        service.decide(proposal.id, _request(ProposalStatus.ACCEPTED), current_user=admin_user)
    db_session.rollback()
    assert repository.get_by_id(proposal.id).status == ProposalStatus.PROPOSED.value
    assert (
        ProposalDecisionRepository(db_session).list_for_proposal(
            proposal_id=proposal.id, limit=10, offset=0
        )[1]
        == 0
    )


def test_nonexistent_proposal_is_indistinguishable_from_unauthorized(
    db_session: Session, admin_user: User
) -> None:
    with pytest.raises(ClinicalProposalNotFoundError):
        ClinicalProposalDecisionService(db_session).decide(
            uuid.uuid4(), _request(ProposalStatus.ACCEPTED), current_user=admin_user
        )


# --- audit ------------------------------------------------------------------


def test_audit_records_who_what_when_and_which_version(
    db_session: Session, admin_user: User
) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    result = ClinicalProposalDecisionService(db_session).decide(
        proposal.id,
        _request(ProposalStatus.REJECTED, decision_reason="already discussed"),
        current_user=clinician,
        correlation_id="corr-9",
    )

    events = (
        db_session.execute(select(AuditEvent).where(AuditEvent.entity_id == proposal.id))
        .scalars()
        .all()
    )
    decided = [e for e in events if e.action == "clinical_proposal.decided"]
    assert len(decided) == 1
    metadata = decided[0].event_metadata
    assert metadata["proposal_id"] == str(proposal.id)
    assert metadata["decision"] == "rejected"
    assert metadata["proposal_version"] == 1
    assert metadata["correlation_id"] == "corr-9"
    assert decided[0].actor_id == clinician.id
    # Identifiers and counts only - never proposal content.
    assert "action" not in metadata
    assert "rationale" not in metadata
    assert result.decision.decided_at is not None


# --- idempotency ------------------------------------------------------------


def test_same_idempotency_key_records_one_decision(
    client: TestClient, admin_user: User, db_session: Session
) -> None:
    from tests.conftest import auth_header

    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    db_session.commit()
    headers = {
        **auth_header(clinician),
        "Idempotency-Key": "decision-replay",
        "Content-Type": "application/json",
    }
    payload = {"decision": "accepted", "expected_version": 1}

    first = client.post(
        f"/api/v1/clinical-proposals/{proposal.id}/decision", json=payload, headers=headers
    )
    replay = client.post(
        f"/api/v1/clinical-proposals/{proposal.id}/decision", json=payload, headers=headers
    )

    assert first.status_code == 200, first.text
    assert replay.status_code == 200
    assert replay.json() == first.json()

    decisions = (
        db_session.execute(
            select(ProposalDecision).where(ProposalDecision.proposal_id == proposal.id)
        )
        .scalars()
        .all()
    )
    assert len(decisions) == 1, "a retry must not create a second decision"


# --- atomicity ---------------------------------------------------------------


def test_a_failed_decision_leaves_no_partial_state(db_session: Session, admin_user: User) -> None:
    _repo, proposal = _make_proposal(db_session, created_by=admin_user)
    clinician = _clinician_for(db_session, proposal, admin_user)
    service = ClinicalProposalDecisionService(db_session)
    before = (proposal.status, proposal.version)

    with pytest.raises(InvalidProposalModificationError):
        service.decide(
            proposal.id,
            _request(ProposalStatus.MODIFIED, modification="delete allergy record"),
            current_user=clinician,
        )

    db_session.rollback()
    verify = ClinicalProposalRepository(db_session).get_by_id(proposal.id)
    assert (verify.status, verify.version) == before
    decisions, total = ProposalDecisionRepository(db_session).list_for_proposal(
        proposal_id=proposal.id, limit=10, offset=0
    )
    assert total == 0
    assert not decisions
