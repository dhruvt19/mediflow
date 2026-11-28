"""Phase 11C-4: clinician decision handling for clinical proposals.

    authenticate -> lookup proposal -> resolve ownership -> authorize
                 -> validate decision -> optimistic-concurrency guard
                 -> immutable decision event -> projection update -> audit

The clinician decides. The application records. A proposal decision changes
**only** the proposal's own lifecycle projection and appends an immutable
decision/audit record - it never touches patient, encounter, intake or
clinical-document state.

Everything here runs inside one transaction. The service never commits:
commit ownership stays with ``IdempotencyService.run`` at the API boundary, so
a failure rolls back the decision event, the projection update and the audit
event together.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import (
    ClinicalProposalDecisionNotAllowedError,
    ClinicalProposalNotFoundError,
    ConcurrentModificationError,
    InvalidProposalModificationError,
)
from app.core.logging import get_logger
from app.models.clinical_proposal import ClinicalProposal as ClinicalProposalRecord
from app.models.enums import AuditAction, UserRole
from app.models.proposal_decision import ProposalDecision as ProposalDecisionRecord
from app.models.user import User
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.repositories.proposal_decision_repository import ProposalDecisionRepository
from app.schemas.clinical_proposal import (
    ClinicalProposal,
    ProposalDecision,
    ProposalDecisionRequest,
    ProposalDecisionResponse,
    ProposalStatus,
    is_safe_modification,
    require_transition,
)
from app.services.audit_service import AuditService
from app.services.patient_access import PatientAccessService

logger = get_logger(__name__)


class ClinicalProposalDecisionService:
    """Records one clinician decision against one proposal version."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._proposals = ClinicalProposalRepository(session)
        self._decisions = ProposalDecisionRepository(session)
        self._access = PatientAccessService(session)
        self._audit = AuditService(session)

    def decide(
        self,
        proposal_id: uuid.UUID,
        request: ProposalDecisionRequest,
        *,
        current_user: User,
        correlation_id: str | None = None,
    ) -> ProposalDecisionResponse:
        """Apply one decision, atomically.

        Order matters: the proposal is looked up first so ownership can be
        authorized before anything is written; the snapshot is captured before
        the projection moves; and the version guard runs before the decision
        event is created, so a stale attempt writes nothing at all.
        """

        proposal = self._proposals.get_by_id(proposal_id)
        if proposal is None or not self._access.may_read(
            proposal.patient_id, current_user=current_user
        ):
            # Identical 404 for "does not exist" and "not yours".
            raise ClinicalProposalNotFoundError()
        if current_user.role is not UserRole.DOCTOR:
            # AUD-015: access scope alone let an administrator decide a clinical
            # proposal. Reading it is fine; deciding it is a clinician's act.
            raise ClinicalProposalDecisionNotAllowedError()

        snapshot = self._snapshot(proposal)

        # Deterministic decision validation. The request schema already enforces
        # the structural rules; this layer owns the safety boundary.
        if request.decision is ProposalStatus.MODIFIED and not is_safe_modification(
            request.modification or ""
        ):
            raise InvalidProposalModificationError()

        # Optimistic concurrency first: a stale attempt must report *why* it
        # failed. The version guard below re-checks atomically for real races.
        if proposal.version != request.expected_version:
            raise ConcurrentModificationError(
                "This proposal was decided by another request. Reload and try again."
            )

        # Single authoritative transition policy (11C-1). The ORM stores the
        # status as its string value; the policy is keyed by the enum.
        require_transition(ProposalStatus(proposal.status), request.decision)

        # Optimistic concurrency: a stale expected_version writes nothing.
        updated = self._proposals.apply_status(
            proposal, expected_version=request.expected_version, status=request.decision.value
        )
        if not updated:
            raise ConcurrentModificationError(
                "This proposal was decided by another request. Reload and try again."
            )

        decided_at = datetime.now(UTC)
        decision = self._decisions.create(
            proposal_id=proposal.id,
            proposal_version=request.expected_version,
            decision=request.decision.value,
            decision_reason=request.decision_reason,
            modification=request.modification,
            proposal_snapshot=snapshot,
            decided_by=current_user.id,
            decided_at=decided_at,
            correlation_id=correlation_id,
        )

        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.CLINICAL_PROPOSAL_DECIDED.value,
            entity_type="clinical_proposal",
            entity_id=proposal.id,
            metadata={
                "proposal_id": str(proposal.id),
                "decision": request.decision.value,
                "proposal_version": request.expected_version,
                "patient_id": str(proposal.patient_id),
                "correlation_id": correlation_id,
                # Counts and identifiers only - never proposal content.
                "evidence_count": len(snapshot.get("evidence") or ()),
                "conflict_count": len(snapshot.get("conflicts") or ()),
            },
        )
        logger.info(
            "clinical proposal decided (proposal_id=%s, decision=%s, version=%s)",
            proposal.id,
            request.decision.value,
            request.expected_version,
        )

        decided = self._proposals.get_by_id(proposal.id)
        if decided is None:  # pragma: no cover - the row was just written
            raise ClinicalProposalNotFoundError()
        return ProposalDecisionResponse(
            proposal=self._projection(decided),
            decision=self._decision_projection(decision),
        )

    def get_proposal(self, proposal_id: uuid.UUID, *, current_user: User) -> ClinicalProposal:
        proposal = self._proposals.get_by_id(proposal_id)
        if proposal is None or not self._access.may_read(
            proposal.patient_id, current_user=current_user
        ):
            raise ClinicalProposalNotFoundError()
        return self._projection(proposal)

    def list_decisions(
        self, proposal_id: uuid.UUID, *, current_user: User, limit: int, offset: int
    ) -> tuple[tuple[ProposalDecision, ...], int]:
        self.get_proposal(proposal_id, current_user=current_user)
        items, total = self._decisions.list_for_proposal(
            proposal_id=proposal_id, limit=limit, offset=offset
        )
        return tuple(self._decision_projection(item) for item in items), total

    def list_for_patient(
        self,
        patient_id: uuid.UUID,
        *,
        current_user: User,
        limit: int,
        offset: int,
        encounter_id: uuid.UUID | None = None,
        status: str | None = None,
    ) -> tuple[list[ClinicalProposal], int]:
        """Authorized, patient-scoped proposal listing.

        Authorization first - an unauthorized patient id must not become a
        query that leaks whether proposals exist.
        """

        if not self._access.may_read(patient_id, current_user=current_user):
            raise ClinicalProposalNotFoundError()
        records, total = self._proposals.list_filtered(
            patient_id=patient_id,
            encounter_id=encounter_id,
            status=status,
            limit=limit,
            offset=offset,
        )
        return [self._projection(record) for record in records], total

    # -- internals ------------------------------------------------------

    @staticmethod
    def _snapshot(proposal: ClinicalProposalRecord) -> dict[str, Any]:
        """The proposal exactly as the clinician saw it.

        Identity and ownership travel with the snapshot because "what was
        shown" includes *which* proposal and *whose* patient - without them the
        history cannot be attributed. Pure ORM bookkeeping (``updated_at``,
        raw JSONB wrappers) is deliberately excluded.
        """

        return {
            "id": str(proposal.id),
            "patient_id": str(proposal.patient_id),
            "encounter_id": str(proposal.encounter_id) if proposal.encounter_id else None,
            "kind": proposal.kind,
            "action": proposal.action,
            "rationale": proposal.rationale,
            "grounding_verdict": proposal.grounding_verdict,
            "grounding_reason": proposal.grounding_reason,
            "evidence": proposal.evidence,
            "evidence_refs": proposal.evidence_refs,
            "conflicts": proposal.conflicts,
            "information_gaps": proposal.information_gaps,
            "proposer": proposal.proposer,
            "status": proposal.status,
            "version": proposal.version,
            "correlation_id": proposal.correlation_id,
            "created_by_id": str(proposal.created_by_id),
            "created_at": proposal.created_at.isoformat(),
        }

    @staticmethod
    def _decision_projection(record: ProposalDecisionRecord) -> ProposalDecision:
        """ORM row -> schema value object.

        The repository speaks in the persistence model; the API contract is the
        11C-1 schema. Keeping the conversion here means the two never leak into
        each other.
        """

        return ProposalDecision(
            id=record.id,
            proposal_id=record.proposal_id,
            proposal_version=record.proposal_version,
            decision=ProposalStatus(record.decision),
            decided_by=record.decided_by,
            decided_at=record.decided_at,
            decision_reason=record.decision_reason,
            modification=record.modification,
            proposal_snapshot=ClinicalProposal.model_validate(record.proposal_snapshot),
            correlation_id=record.correlation_id,
        )

    @staticmethod
    def _projection(record: ClinicalProposalRecord) -> ClinicalProposal:
        from app.llm.fact_assertion import FactVerdict, VerdictReason
        from app.schemas.clinical_proposal import ProposalKind, ProposalProvenance
        from app.schemas.pre_visit_summary import ClaimSource, InformationGap, SummaryConflict

        return ClinicalProposal(
            id=record.id,
            patient_id=record.patient_id,
            encounter_id=record.encounter_id,
            version=record.version,
            kind=ProposalKind(record.kind),
            action=record.action,
            rationale=record.rationale,
            grounding_verdict=FactVerdict(record.grounding_verdict),
            grounding_reason=VerdictReason(record.grounding_reason),
            evidence=tuple(ClaimSource(**item) for item in record.evidence),
            evidence_refs=tuple(record.evidence_refs),
            conflicts=tuple(SummaryConflict(**item) for item in record.conflicts),
            gaps=tuple(InformationGap(**item) for item in record.information_gaps),
            status=ProposalStatus(record.status),
            proposer=ProposalProvenance(**record.proposer),
            correlation_id=record.correlation_id,
            created_by_id=record.created_by_id,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
