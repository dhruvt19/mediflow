"""Phase 11C-2 persistence tests: proposal projection + immutable decision history.

The invariant under test is the one the whole design rests on::

    ClinicalProposal   = current mutable projection
    ProposalDecision   = immutable historical event

so history can be reconstructed after the projection has moved on.

These tests use real committed rows (``raw_session_factory``), so identities
are unique per test and ``shared_admin`` is used instead of a per-test user:
audit rows are append-only and reference ``users``, so test users can never be
deleted. ``committed_state`` is deliberately NOT used here - ``proposal_decisions``
is itself append-only, so its rows cannot be cleaned up and would block
deletion of the proposals they reference.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.repositories.proposal_decision_repository import ProposalDecisionRepository
from app.schemas.clinical_proposal import (
    ClaimSource,
    InformationGap,
    InvalidProposalTransitionError,
    ProposalKind,
    ProposalProvenance,
    ProposalStatus,
    SummaryConflict,
    require_transition,
)
from app.schemas.clinical_proposal import (
    ClinicalProposal as ClinicalProposalSchema,
)
from app.schemas.pre_visit_summary import (
    InformationGapOrigin,
    InformationGapStatus,
)
from tests.committed_cleanup import shared_admin
from tests.raw_factories import make_encounter, make_patient

_PROVENANCE = ProposalProvenance(
    llm_provider="test",
    llm_model="test-model",
    prompt_version="pre_visit_summary.v1",
    proposal_schema_version="clinical_proposal.v1",
    assertion_lexicon_version="1.1.0",
)


def _rich_snapshot() -> dict:
    """A proposal snapshot carrying every field the contract requires."""

    proposal = ClinicalProposalSchema(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        encounter_id=uuid.uuid4(),
        version=1,
        kind=ProposalKind.RECONCILE_CONFLICTING_RECORDS,
        action="Consider reconciling the divergent medication records.",
        rationale="Two medication records hold different values.",
        grounding_verdict=FactVerdict.SUPPORTED,
        grounding_reason=VerdictReason.VALUE_CONFLICT,
        evidence=(
            ClaimSource(
                source_kind="clinician_documented",
                encounter_id=uuid.uuid4(),
                intake_id=None,
                document_id=uuid.uuid4(),
                recorded_at=datetime(2026, 8, 1, tzinfo=UTC),
            ),
        ),
        evidence_refs=("document:abc123",),
        conflicts=(
            SummaryConflict(
                field="medications",
                values=("X", "Y"),
                newer_value="Y",
                older_value="X",
                source_dates=(datetime(2026, 8, 1, tzinfo=UTC), datetime(2026, 9, 1, tzinfo=UTC)),
            ),
        ),
        gaps=(
            InformationGap(
                field="allergies",
                status=InformationGapStatus.NOT_ASKED,
                origin=InformationGapOrigin.INTAKE,
            ),
        ),
        proposer=_PROVENANCE,
        created_by_id=uuid.uuid4(),
        created_at=datetime(2026, 9, 29, tzinfo=UTC),
    )
    return proposal.model_dump(mode="json")


def _create_proposal(session, admin, patient_id, *, encounter_id=None, snapshot=None):
    return ClinicalProposalRepository(session).create(
        patient_id=patient_id,
        encounter_id=encounter_id,
        kind="reconcile_conflicting_records",
        action="Consider reconciling the divergent medication records.",
        rationale="Two medication records hold different values.",
        grounding_verdict="supported",
        grounding_reason="value_conflict",
        evidence=[],
        evidence_refs=["document:abc123"],
        conflicts=[],
        information_gaps=[],
        proposer=_PROVENANCE.model_dump(mode="json"),
        correlation_id="corr-1",
        created_by_id=admin.id,
    )


def _create_decision(session, proposal, *, decision, **overrides):
    return ProposalDecisionRepository(session).create(
        proposal_id=proposal.id,
        proposal_version=proposal.version,
        decision=decision,
        decision_reason=overrides.get("decision_reason"),
        modification=overrides.get("modification"),
        proposal_snapshot=overrides.get("proposal_snapshot") or _rich_snapshot(),
        decided_by=overrides.get("decided_by") or shared_admin().id,
        decided_at=overrides.get("decided_at") or datetime.now(UTC),
        correlation_id=overrides.get("correlation_id"),
    )


@pytest.fixture
def proposal_env(raw_session_factory):
    session = raw_session_factory()
    admin = shared_admin()
    patient = make_patient(session, created_by_id=admin.id)
    encounter = make_encounter(
        session,
        patient_id=patient.id,
        assigned_doctor_id=admin.id,
        created_by_id=admin.id,
    )
    yield session, admin, patient, encounter
    session.rollback()
    session.close()


# --- proposal creation / retrieval -----------------------------------------


def test_created_proposal_starts_proposed_at_version_one(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    assert proposal.status == ProposalStatus.PROPOSED.value
    assert proposal.version == 1
    assert proposal.patient_id == patient.id
    assert proposal.encounter_id == encounter.id


def test_retrieval_preserves_every_proposal_field(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    created = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    fetched = ClinicalProposalRepository(session).get_by_id(created.id)
    assert fetched is not None
    assert fetched.kind == "reconcile_conflicting_records"
    assert fetched.action.startswith("Consider reconciling")
    assert fetched.grounding_verdict == "supported"
    assert fetched.grounding_reason == "value_conflict"
    assert fetched.evidence_refs == ["document:abc123"]
    assert fetched.proposer["llm_model"] == "test-model"
    assert fetched.correlation_id == "corr-1"


# --- snapshot preservation --------------------------------------------------


def test_decision_snapshot_preserves_every_required_field(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    snapshot = _rich_snapshot()
    decision = _create_decision(session, proposal, decision="accepted", proposal_snapshot=snapshot)
    session.commit()

    assert decision.proposal_snapshot["action"] == snapshot["action"]
    assert decision.proposal_snapshot["rationale"] == snapshot["rationale"]
    assert decision.proposal_snapshot["evidence"] == snapshot["evidence"]
    assert decision.proposal_snapshot["proposer"] == snapshot["proposer"]
    assert decision.proposal_snapshot["conflicts"] == snapshot["conflicts"]
    assert decision.proposal_snapshot["gaps"] == snapshot["gaps"]
    assert decision.proposal_snapshot["version"] == 1


# --- decision creation ------------------------------------------------------


def test_accepted_decision_records_who_when_and_what(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    when = datetime(2026, 9, 29, 12, 0, tzinfo=UTC)
    decision = _create_decision(
        session,
        proposal,
        decision="accepted",
        decided_by=admin.id,
        decided_at=when,
        correlation_id="corr-2",
    )
    session.commit()

    assert decision.proposal_id == proposal.id
    assert decision.proposal_version == 1
    assert decision.decided_by == admin.id
    assert decision.decided_at == when
    assert decision.correlation_id == "corr-2"


def test_modified_decision_persists_the_modification(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    decision = _create_decision(
        session,
        proposal,
        decision="modified",
        modification="Consider asking about duration instead.",
    )
    session.commit()

    assert decision.decision == "modified"
    assert decision.modification == "Consider asking about duration instead."


def test_rejected_decision_persists_the_reason(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    decision = _create_decision(
        session, proposal, decision="rejected", decision_reason="Already addressed today."
    )
    session.commit()

    assert decision.decision == "rejected"
    assert decision.decision_reason == "Already addressed today."


# --- immutability (database-level, not service-level) ------------------------


def test_decision_rows_reject_update_at_the_database(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    decision = _create_decision(session, proposal, decision="accepted")
    session.commit()

    with pytest.raises(Exception, match="append-only"):
        session.execute(
            text("UPDATE proposal_decisions SET decision = 'rejected' WHERE id = :id"),
            {"id": decision.id},
        )
    session.rollback()


def test_decision_rows_reject_delete_at_the_database(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    decision = _create_decision(session, proposal, decision="accepted")
    session.commit()

    with pytest.raises(Exception, match="append-only"):
        session.execute(text("DELETE FROM proposal_decisions WHERE id = :id"), {"id": decision.id})
    session.rollback()


def test_proposal_rows_stay_mutable_because_they_are_a_projection(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    session.execute(
        text("UPDATE clinical_proposals SET status = 'accepted', version = 2 WHERE id = :id"),
        {"id": proposal.id},
    )
    session.commit()
    session.refresh(proposal)
    assert proposal.status == "accepted"


# --- snapshot independence (mandatory) --------------------------------------


def test_snapshot_is_independent_of_the_living_proposal(proposal_env) -> None:
    """The decision must still describe v1 after the proposal has moved on."""

    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    original_action = proposal.action

    snapshot = _rich_snapshot()
    # Make the snapshot wording distinct from the row's, so this test proves the
    # snapshot is stored verbatim rather than derived from the living row.
    snapshot["action"] = "SNAPSHOT ACTION - exactly as displayed at v1"
    _create_decision(session, proposal, decision="accepted", proposal_snapshot=snapshot)
    session.commit()

    # Mutate the living proposal: status advances and the wording changes.
    proposal.action = "Consider reviewing the medication list."
    proposal.status = "accepted"
    proposal.version = 2
    session.add(proposal)
    session.commit()

    reread = ProposalDecisionRepository(session).get_for_version(
        proposal_id=proposal.id, proposal_version=1
    )
    assert reread is not None
    assert reread.proposal_snapshot["action"] == "SNAPSHOT ACTION - exactly as displayed at v1"
    assert reread.proposal_snapshot["action"] != proposal.action
    assert reread.proposal_snapshot["action"] != original_action
    assert reread.proposal_snapshot["version"] == 1


def test_decision_for_a_version_returns_that_versions_snapshot(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    _create_decision(session, proposal, decision="rejected", decision_reason="not relevant")
    session.commit()

    found = ProposalDecisionRepository(session).get_for_version(
        proposal_id=proposal.id, proposal_version=1
    )
    assert found is not None
    assert found.decision == "rejected"


# --- history is never collapsed ---------------------------------------------


def test_multiple_decisions_remain_independently_readable(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    first = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    _create_decision(
        session, first, decision="accepted", decided_at=datetime(2026, 9, 1, tzinfo=UTC)
    )
    second = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    _create_decision(session, second, decision="rejected", decision_reason="duplicate")
    session.commit()

    items, total = ProposalDecisionRepository(session).list_for_proposal(
        proposal_id=first.id, limit=10, offset=0
    )
    assert total == 1
    assert items[0].decision == "accepted"

    latest = ProposalDecisionRepository(session).latest_for_proposal(proposal_id=second.id)
    assert latest is not None and latest.decision == "rejected"


# --- terminal protection (domain layer) -------------------------------------


def test_terminal_transition_is_rejected_by_the_domain_contract() -> None:
    with pytest.raises(InvalidProposalTransitionError):
        require_transition(ProposalStatus.ACCEPTED, ProposalStatus.REJECTED)


# --- version invariants ------------------------------------------------------


def test_version_starts_at_one_and_is_positive(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()
    assert proposal.version == 1


def test_non_positive_version_is_rejected_by_the_database(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    with pytest.raises(SQLAlchemyError):
        session.execute(
            text("UPDATE clinical_proposals SET version = 0 WHERE id = :id"), {"id": proposal.id}
        )
    session.rollback()


def test_decision_requires_a_positive_proposal_version(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    with pytest.raises(SQLAlchemyError):
        ProposalDecisionRepository(session).create(
            proposal_id=proposal.id,
            proposal_version=0,
            decision="accepted",
            decision_reason=None,
            modification=None,
            proposal_snapshot=_rich_snapshot(),
            decided_by=admin.id,
            decided_at=datetime.now(UTC),
            correlation_id=None,
        )
    session.rollback()


# --- optimistic concurrency primitive ---------------------------------------


def test_stale_status_update_is_rejected(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()
    repository = ClinicalProposalRepository(session)

    assert repository.apply_status(proposal, expected_version=1, status="accepted") is True
    session.commit()

    assert repository.apply_status(proposal, expected_version=1, status="rejected") is False
    session.rollback()


def test_status_update_advances_the_version_atomically(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    ClinicalProposalRepository(session).apply_status(
        proposal, expected_version=1, status="accepted"
    )
    session.commit()

    reread = ClinicalProposalRepository(session).get_by_id(proposal.id)
    assert reread is not None
    assert reread.version == 2
    assert reread.status == "accepted"


# --- foreign-key / delete policy --------------------------------------------


def test_invalid_patient_cannot_create_a_proposal(proposal_env) -> None:
    session, admin, _patient, encounter = proposal_env
    with pytest.raises(SQLAlchemyError):
        _create_proposal(session, admin, uuid.uuid4(), encounter_id=encounter.id)
    session.rollback()


def test_invalid_encounter_cannot_create_a_proposal(proposal_env) -> None:
    session, admin, patient, _encounter = proposal_env
    with pytest.raises(SQLAlchemyError):
        _create_proposal(session, admin, patient.id, encounter_id=uuid.uuid4())
    session.rollback()


def test_invalid_user_cannot_create_a_decision(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    session.commit()

    with pytest.raises(SQLAlchemyError):
        _create_decision(session, proposal, decision="accepted", decided_by=uuid.uuid4())
    session.rollback()


def test_decision_cannot_be_orphaned_from_its_proposal(proposal_env) -> None:
    session, admin, patient, encounter = proposal_env
    with pytest.raises(SQLAlchemyError):
        _create_decision(session, _FakeProposal(uuid.uuid4()), decision="accepted")
    session.rollback()


class _FakeProposal:
    """Stands in for a proposal id that does not exist."""

    def __init__(self, proposal_id: uuid.UUID) -> None:
        self.id = proposal_id
        self.version = 1


def test_proposal_with_decisions_cannot_be_deleted(proposal_env) -> None:
    """FK policy is NO ACTION: history cannot disappear by deleting the parent."""

    session, admin, patient, encounter = proposal_env
    proposal = _create_proposal(session, admin, patient.id, encounter_id=encounter.id)
    _create_decision(session, proposal, decision="accepted")
    session.commit()

    with pytest.raises(SQLAlchemyError):
        session.execute(text("DELETE FROM clinical_proposals WHERE id = :id"), {"id": proposal.id})
    session.rollback()
