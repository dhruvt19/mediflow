"""Phase 11C-1 domain contract tests: proposal lifecycle and safety boundary.

These are contract tests for the domain model only - no database, no LLM.
They exist to pin the invariants 11C must not drift from:

* the proposal lifecycle is closed (no terminal -> terminal moves);
* the proposal taxonomy cannot represent a clinical action;
* proposal language must stay advisory;
* a decision record is always self-consistent;
* the untrusted model draft cannot express a state change.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.llm.schemas import ProposalDraft
from app.schemas.clinical_proposal import (
    ALLOWED_PROPOSAL_TRANSITIONS,
    TERMINAL_PROPOSAL_STATUSES,
    ClinicalProposal,
    InvalidProposalTransitionError,
    ProposalDecision,
    ProposalDecisionRequest,
    ProposalKind,
    ProposalProvenance,
    ProposalStatus,
    is_advisory_language,
    require_transition,
    transition_allowed,
)

_PROVENANCE = ProposalProvenance(
    llm_provider="test",
    llm_model="test-model",
    prompt_version="pre_visit_summary.v1",
    proposal_schema_version="clinical_proposal.v1",
    assertion_lexicon_version="1.1.0",
)


def _proposal(**overrides) -> ClinicalProposal:
    values = {
        "id": uuid.uuid4(),
        "patient_id": uuid.uuid4(),
        "encounter_id": None,
        "version": 1,
        "kind": ProposalKind.CONFIRM_MISSING_INFORMATION,
        "action": "Consider confirming the allergy history.",
        "rationale": "The allergy field is not established in the record.",
        "grounding_verdict": FactVerdict.SUPPORTED,
        "grounding_reason": VerdictReason.ESTABLISHED,
        "evidence": (),
        "evidence_refs": (),
        "conflicts": (),
        "gaps": (),
        "status": ProposalStatus.PROPOSED,
        "proposer": _PROVENANCE,
        "correlation_id": None,
        "created_by_id": uuid.uuid4(),
        "created_at": datetime.now(UTC),
    }
    values.update(overrides)
    return ClinicalProposal(**values)


def _decision(**overrides) -> ProposalDecision:
    values = {
        "id": uuid.uuid4(),
        "proposal_id": uuid.uuid4(),
        "proposal_version": 1,
        "decision": ProposalStatus.ACCEPTED,
        "decided_by": uuid.uuid4(),
        "decided_at": datetime.now(UTC),
        "decision_reason": None,
        "modification": None,
        "proposal_snapshot": _proposal(),
    }
    values.update(overrides)
    return ProposalDecision(**values)


# --- lifecycle -------------------------------------------------------------


def test_transition_table_covers_every_status() -> None:
    assert set(ALLOWED_PROPOSAL_TRANSITIONS) == set(ProposalStatus)


def test_proposed_may_become_any_decision() -> None:
    for target in (ProposalStatus.ACCEPTED, ProposalStatus.MODIFIED, ProposalStatus.REJECTED):
        assert transition_allowed(ProposalStatus.PROPOSED, target)


def test_terminal_states_are_immutable() -> None:
    for status in TERMINAL_PROPOSAL_STATUSES:
        assert ALLOWED_PROPOSAL_TRANSITIONS[status] == frozenset()


def test_accepted_can_never_become_rejected() -> None:
    assert not transition_allowed(ProposalStatus.ACCEPTED, ProposalStatus.REJECTED)
    with pytest.raises(InvalidProposalTransitionError):
        require_transition(ProposalStatus.ACCEPTED, ProposalStatus.REJECTED)


def test_no_status_may_return_to_proposed() -> None:
    for status in TERMINAL_PROPOSAL_STATUSES:
        assert not transition_allowed(status, ProposalStatus.PROPOSED)


def test_require_transition_permits_a_legal_move() -> None:
    require_transition(ProposalStatus.PROPOSED, ProposalStatus.REJECTED)


# --- scope boundary --------------------------------------------------------


def test_proposal_taxonomy_has_no_clinical_action() -> None:
    """The boundary is structural: such a proposal cannot be represented."""

    values = {member.value for member in ProposalKind}
    for forbidden in ("diagnose", "prescribe", "dosage", "treatment", "risk_score"):
        assert not any(forbidden in value for value in values)


def test_advisory_language_is_accepted() -> None:
    for text in (
        "Consider reviewing the medication list.",
        "Consider confirming the allergy history.",
        "Consider reconciling the divergent medication records.",
    ):
        assert is_advisory_language(text)


@pytest.mark.parametrize(
    "text",
    [
        "The patient has diabetes.",
        "The patient should start metformin.",
        "Start aspirin.",
        "Stop warfarin.",
        "Increase the dose.",
        "Prescribe amoxicillin.",
        "The diagnosis is pneumonia.",
        "Risk score is high.",
    ],
)
def test_clinical_conclusions_are_not_advisory(text: str) -> None:
    assert not is_advisory_language(text)


def test_proposal_can_record_ungrounded_evidence_without_claiming_support() -> None:
    proposal = _proposal(
        grounding_verdict=FactVerdict.UNSUPPORTED,
        grounding_reason=VerdictReason.CONCEPT_ABSENT,
    )
    assert proposal.is_grounded is False


def test_only_supported_evidence_makes_a_proposal_grounded() -> None:
    assert _proposal().is_grounded is True


# --- decision records ------------------------------------------------------


def test_decision_cannot_record_the_undecided_state() -> None:
    with pytest.raises(ValidationError):
        _decision(decision=ProposalStatus.PROPOSED)


def test_modified_decision_must_carry_the_modification() -> None:
    with pytest.raises(ValidationError):
        _decision(decision=ProposalStatus.MODIFIED, modification=None)
    ok = _decision(decision=ProposalStatus.MODIFIED, modification="Consider asking about duration.")
    assert ok.modification is not None


def test_only_modified_decisions_carry_a_modification() -> None:
    with pytest.raises(ValidationError):
        _decision(decision=ProposalStatus.ACCEPTED, modification="something")


def test_rejected_decision_must_carry_a_reason() -> None:
    with pytest.raises(ValidationError):
        _decision(decision=ProposalStatus.REJECTED)
    ok = _decision(decision=ProposalStatus.REJECTED, decision_reason="Already addressed today.")
    assert ok.decision_reason == "Already addressed today."


def test_decision_snapshot_preserves_what_was_shown() -> None:
    proposal = _proposal()
    decision = _decision(proposal_id=proposal.id, proposal_snapshot=proposal)
    assert decision.proposal_snapshot is proposal


def test_decision_request_enforces_version_and_reason() -> None:
    request = ProposalDecisionRequest(
        decision=ProposalStatus.REJECTED, expected_version=3, decision_reason="no"
    )
    assert request.expected_version == 3

    with pytest.raises(ValidationError):
        ProposalDecisionRequest(decision=ProposalStatus.REJECTED, expected_version=3)

    with pytest.raises(ValidationError):
        ProposalDecisionRequest(
            decision=ProposalStatus.PROPOSED, expected_version=3, decision_reason="x"
        )

    with pytest.raises(ValidationError):
        ProposalDecisionRequest(decision=ProposalStatus.ACCEPTED, expected_version=0)


# --- untrusted model draft --------------------------------------------------


def test_model_draft_cannot_express_a_state_change() -> None:
    """Model output is DATA - no field in the draft can command the app."""

    fields = set(ProposalDraft.model_fields)
    for forbidden in ("command", "action_type", "apply", "update_patient", "status", "decision"):
        assert forbidden not in fields


def test_model_draft_keeps_category_untrusted() -> None:
    """``kind`` is a plain string: validation maps it, never the model."""

    field = ProposalDraft.model_fields["kind"]
    assert field.annotation is str


def test_model_draft_rejects_empty_action() -> None:
    with pytest.raises(ValidationError):
        ProposalDraft(kind="review_medication_list", action="")
