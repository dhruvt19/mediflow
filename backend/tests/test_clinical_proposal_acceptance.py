"""Phase 11C-9 end-to-end acceptance of the clinical-proposal workflow.

Walks the complete flow against the real database and asserts the resulting
rows, not just HTTP status codes:

    generate -> persist -> audit -> review -> decide -> immutable history -> audit
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConcurrentModificationError
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.schemas import ProposalDraft, ProposalDraftBatch
from app.models.audit_event import AuditEvent
from app.models.enums import UserRole
from app.models.proposal_decision import ProposalDecision
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.repositories.proposal_decision_repository import ProposalDecisionRepository
from app.schemas.clinical_proposal import ProposalDecisionRequest, ProposalStatus
from app.services.clinical_proposal_decision_service import ClinicalProposalDecisionService
from app.services.clinical_proposal_service import ClinicalProposalService
from tests.committed_cleanup import shared_admin
from tests.raw_factories import make_encounter, make_patient, make_user


class _StubGenerator:
    provider_name = "stub"
    model_name = "stub-model"
    prompt_version = "clinical_proposal.v1"

    def generate(self, *, evidence_payload: str):
        return ProposalDraftBatch(
            proposals=[
                ProposalDraft(
                    kind="confirm_missing_information",
                    action="Review whether the allergy history should be clarified.",
                    rationale="Allergy history is not established in the record.",
                    evidence_source_ids=["gap:allergies"],
                )
            ]
        )


def _seed_proposal(session: Session, *, admin, patient_id):
    service = ClinicalProposalService(session, generator=_StubGenerator())
    proposals = service.generate_proposals(patient_id, current_user=admin)
    session.commit()
    return service, proposals


def _clinician_for(session: Session, patient_id, admin):
    """A doctor caring for the patient: only clinicians decide proposals (AUD-015)."""
    doctor = make_user(session, role=UserRole.DOCTOR)
    make_encounter(
        session, patient_id=patient_id, assigned_doctor_id=doctor.id, created_by_id=admin.id
    )
    session.commit()
    return doctor


def test_end_to_end_generation_review_and_decision_history(db_session: Session) -> None:
    admin = shared_admin()
    patient = make_patient(db_session, created_by_id=admin.id)
    db_session.commit()

    service, proposals = _seed_proposal(db_session, admin=admin, patient_id=patient.id)
    clinician = _clinician_for(db_session, patient.id, admin)
    assert len(proposals) == 1
    proposal = proposals[0]

    # 6-7. Persisted and audited.
    row = ClinicalProposalRepository(db_session).get_by_id(proposal.id)
    assert row is not None
    assert row.status == ProposalStatus.PROPOSED.value
    assert row.version == 1
    assert row.proposer["assertion_lexicon_version"] == ASSERTION_LEXICON_VERSION
    generation_events = [
        event
        for event in db_session.execute(
            select(AuditEvent).where(AuditEvent.entity_id == patient.id)
        )
        .scalars()
        .all()
        if event.action == "clinical_proposal.generated"
    ]
    assert len(generation_events) == 1
    assert generation_events[0].event_metadata["proposal_count"] == 1

    # 8-9. Clinician reviews, then decides.
    decision_service = ClinicalProposalDecisionService(db_session)
    result = decision_service.decide(
        proposal.id,
        ProposalDecisionRequest(
            decision=ProposalStatus.MODIFIED,
            expected_version=1,
            modification="Confirm the current allergy history with the patient.",
        ),
        current_user=clinician,
    )
    db_session.commit()

    # 10. Decision persisted immutably, with the snapshot that was shown.
    decision_row = (
        db_session.execute(
            select(ProposalDecision).where(ProposalDecision.proposal_id == proposal.id)
        )
        .scalars()
        .all()
    )
    assert len(decision_row) == 1
    recorded = decision_row[0]
    assert recorded.decision == "modified"
    assert recorded.proposal_version == 1
    assert recorded.decided_by == clinician.id
    assert recorded.decided_at is not None
    assert recorded.modification == "Confirm the current allergy history with the patient."
    assert recorded.proposal_snapshot["action"] == proposal.action
    assert recorded.proposal_snapshot["version"] == 1

    # The projection advanced; the snapshot did not.
    updated = ClinicalProposalRepository(db_session).get_by_id(proposal.id)
    assert updated.status == ProposalStatus.MODIFIED.value
    assert updated.version == 2
    assert result.proposal.version == 2

    # 11. Audit trail reconstructs the decision.
    decision_events = [
        event
        for event in db_session.execute(
            select(AuditEvent).where(AuditEvent.entity_id == proposal.id)
        )
        .scalars()
        .all()
        if event.action == "clinical_proposal.decided"
    ]
    assert len(decision_events) == 1
    metadata = decision_events[0].event_metadata
    assert metadata["proposal_id"] == str(proposal.id)
    assert metadata["decision"] == "modified"
    assert metadata["proposal_version"] == 1

    # A second decision is impossible: the proposal is terminal.
    try:
        decision_service.decide(
            proposal.id,
            ProposalDecisionRequest(
                decision=ProposalStatus.REJECTED,
                expected_version=2,
                decision_reason="changed my mind",
            ),
            current_user=clinician,
        )
    except Exception:  # noqa: BLE001 - any refusal is acceptable here
        db_session.rollback()
    else:  # pragma: no cover - would be a terminal-state violation
        raise AssertionError("a terminal proposal accepted a second decision")

    history, total = ProposalDecisionRepository(db_session).list_for_proposal(
        proposal_id=proposal.id, limit=10, offset=0
    )
    assert total == 1
    assert history[0].decision == "modified"


def test_end_to_end_rejection_records_its_reason(db_session: Session) -> None:
    admin = shared_admin()
    patient = make_patient(db_session, created_by_id=admin.id)
    db_session.commit()
    _service, proposals = _seed_proposal(db_session, admin=admin, patient_id=patient.id)
    clinician = _clinician_for(db_session, patient.id, admin)

    ClinicalProposalDecisionService(db_session).decide(
        proposals[0].id,
        ProposalDecisionRequest(
            decision=ProposalStatus.REJECTED,
            expected_version=1,
            decision_reason="Not relevant to today's encounter.",
        ),
        current_user=clinician,
    )
    db_session.commit()

    history, total = ProposalDecisionRepository(db_session).list_for_proposal(
        proposal_id=proposals[0].id, limit=10, offset=0
    )
    assert total == 1
    assert history[0].decision_reason == "Not relevant to today's encounter."
    assert history[0].modification is None
    assert history[0].proposal_snapshot["action"] == proposals[0].action


def test_end_to_end_stale_decision_is_rejected_and_leaves_history_intact(
    db_session: Session,
) -> None:
    admin = shared_admin()
    patient = make_patient(db_session, created_by_id=admin.id)
    db_session.commit()
    _service, proposals = _seed_proposal(db_session, admin=admin, patient_id=patient.id)
    clinician = _clinician_for(db_session, patient.id, admin)
    decision_service = ClinicalProposalDecisionService(db_session)

    decision_service.decide(
        proposals[0].id,
        ProposalDecisionRequest(decision=ProposalStatus.ACCEPTED, expected_version=1),
        current_user=clinician,
    )
    db_session.commit()

    try:
        decision_service.decide(
            proposals[0].id,
            ProposalDecisionRequest(
                decision=ProposalStatus.REJECTED,
                expected_version=1,
                decision_reason="stale",
            ),
            current_user=clinician,
        )
    except ConcurrentModificationError:
        db_session.rollback()
    else:  # pragma: no cover
        raise AssertionError("a stale decision was accepted")

    _history, total = ProposalDecisionRepository(db_session).list_for_proposal(
        proposal_id=proposals[0].id, limit=10, offset=0
    )
    assert total == 1
    assert ClinicalProposalRepository(db_session).get_by_id(proposals[0].id).version == 2
