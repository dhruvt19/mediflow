"""Phase 11C-3: clinical proposal generation and grounding.

    authorize -> collect -> bound -> LLM -> parse -> validate -> ground
              -> provenance -> persist (status = PROPOSED)

The LLM proposes. Application code validates. The database persists. The
clinician decides later. Nothing here accepts a proposal automatically, and
nothing here mutates patient, encounter or clinical-document state.

Partial-failure contract (explicit, and tested):

* a **safety violation** or an **unknown proposal kind** fails the whole
  generation with a typed error and persists nothing - a model that produced
  one unsafe proposal has shown its output cannot be trusted;
* an **unsupported / unverifiable** proposal is dropped and the rest of the
  batch persists - absence of support is an ordinary outcome, not a safety
  event.

Generation is not committed here. Transaction ownership stays with the API
boundary (``IdempotencyService.run``) so 11C-6 can wrap this service without
introducing a second transaction model.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import PatientNotFoundError
from app.core.logging import get_logger
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.fact_assertion import FactEvidence
from app.llm.schemas import ProposalDraft
from app.models.enums import AuditAction
from app.models.user import User
from app.repositories.clinical_proposal_repository import ClinicalProposalRepository
from app.schemas.clinical_proposal import (
    ClinicalProposal,
    ProposalProvenance,
    ProposalStatus,
)
from app.schemas.patient_intake import HistoricalFact, PatientHistory
from app.schemas.pre_visit_summary import (
    HistoryBounds,
    InformationGap,
    SummaryConflict,
)
from app.services.audit_service import AuditService
from app.services.clinical_proposal_generator import (
    ClinicalProposalGenerator,
    render_proposal_evidence,
)
from app.services.encounter_reference import require_patient_encounter
from app.services.patient_access import PatientAccessService
from app.services.patient_history_service import PatientHistoryService
from app.services.pre_visit_analysis import (
    ConflictAnalyzer,
    HistoricalFactNormalizer,
    InformationGapAnalyzer,
)
from app.services.proposal_validation import (
    MAX_PROPOSALS_PER_GENERATION,
    GroundingResult,
    ProposalGrounder,
    ProposalSafetyValidator,
)

logger = get_logger(__name__)

#: Semantic groups with no documented fact become record-level information
#: gaps - the same derivation the pre-visit summary uses.
_RECORD_GAP_GROUPS = ("medications", "allergies", "investigations")


def _scoped_to_encounter(history: PatientHistory, encounter_id: uuid.UUID) -> PatientHistory:
    """The same authorized history, narrowed to one visit's items and facts."""

    def _of_visit(facts: tuple[HistoricalFact, ...]) -> tuple[HistoricalFact, ...]:
        return tuple(fact for fact in facts if fact.encounter_id == encounter_id)

    items = tuple(item for item in history.prior_encounters if item.encounter_id == encounter_id)
    scoped = {
        "medications": _of_visit(history.medications),
        "allergies": _of_visit(history.allergies),
        "investigations": _of_visit(history.investigations),
        "documented_diagnoses": _of_visit(history.documented_diagnoses),
    }
    return history.model_copy(
        update={
            "prior_encounters": items,
            **scoped,
            "has_history": bool(items) or any(scoped.values()),
        }
    )


class ProposalGenerationError(RuntimeError):
    """Generation failed as a whole: no proposal may be persisted."""


class ClinicalProposalService:
    """Generates, validates, grounds and persists clinical workflow proposals.

    NOTE ON TRANSACTION BOUNDARIES: this service does not ``commit()``. The
    commit is owned by the caller's outer boundary (``IdempotencyService.run``
    in 11C-6), so the proposals and their audit events commit - or roll back -
    as one atomic unit. A failed generation can therefore never leave a
    partial batch behind.
    """

    def authorize_patient(self, patient_id: uuid.UUID, *, current_user: User) -> None:
        """Check patient visibility without generating, mutating, or auditing."""
        self._access.require_read(patient_id, current_user=current_user)

    def __init__(
        self,
        session: Session,
        *,
        access: PatientAccessService | None = None,
        history: PatientHistoryService | None = None,
        generator: ClinicalProposalGenerator | None = None,
        safety: ProposalSafetyValidator | None = None,
        grounder: ProposalGrounder | None = None,
        proposals: ClinicalProposalRepository | None = None,
    ) -> None:
        self._session = session
        self._access = access or PatientAccessService(session)
        self._history = history or PatientHistoryService(session)
        self._proposals = proposals or ClinicalProposalRepository(session)
        self._audit = AuditService(session)
        self._generator = generator
        self._safety = safety or ProposalSafetyValidator()
        self._grounder = grounder or ProposalGrounder()
        self._normalizer = HistoricalFactNormalizer()
        self._conflicts = ConflictAnalyzer()
        self._gaps = InformationGapAnalyzer()

    # -- generation -----------------------------------------------------

    def generate_proposals(
        self,
        patient_id: uuid.UUID,
        *,
        current_user: User,
        encounter_id: uuid.UUID | None = None,
        correlation_id: str | None = None,
        encounter_limit: int | None = None,
    ) -> tuple[ClinicalProposal, ...]:
        """Generate and persist proposals for one patient.

        Only validated, grounded proposals reach the database, and every one of
        them starts at ``PROPOSED``. Returns the persisted proposals - which
        may be empty when the model found nothing worth reviewing.

        ``encounter_limit`` bounds the history that reaches the model and
        ``encounter_id`` scopes the evidence to that one visit (AUD-049: both
        were documented on the request but ignored).
        """

        # Authorize before reading a single byte of evidence.
        if not self._access.may_read(patient_id, current_user=current_user):
            raise PatientNotFoundError()
        require_patient_encounter(self._session, encounter_id, patient_id=patient_id)

        if encounter_limit is None:
            history = self._history.get_history(patient_id, current_user=current_user)
        else:
            history = self._history.get_history(
                patient_id, current_user=current_user, encounter_limit=encounter_limit
            )
        if encounter_id is not None:
            history = _scoped_to_encounter(history, encounter_id)
        facts, gaps, conflicts, evidence = self._collect(history)
        bounds = HistoryBounds(
            encounter_limit=history.encounter_limit,
            document_limit_per_encounter=history.document_limit_per_encounter,
            encounters_truncated=history.encounters_truncated,
            created_from=history.created_from,
            created_to=history.created_to,
            retrieved_at=history.retrieved_at,
        )
        payload = render_proposal_evidence(
            facts=facts,
            gaps=gaps,
            conflicts=conflicts,
            bounds=bounds,
            has_history=history.has_history,
        )

        if self._generator is None:
            logger.info("proposal generation skipped (generator not configured)")
            return ()

        batch = self._generator.generate(evidence_payload=payload)
        drafts = list(batch.proposals)
        if len(drafts) > MAX_PROPOSALS_PER_GENERATION:
            raise ProposalGenerationError(
                f"a generation may not return more than {MAX_PROPOSALS_PER_GENERATION} proposals"
            )

        provenance = ProposalProvenance(
            llm_provider=getattr(self._generator, "provider_name", None),
            llm_model=getattr(self._generator, "model_name", None),
            prompt_version=self._generator.prompt_version,
            prompt_sha256=getattr(self._generator, "prompt_sha256", None),
            proposal_schema_version="clinical_proposal.v1",
            assertion_lexicon_version=ASSERTION_LEXICON_VERSION,
        )

        persisted: list[ClinicalProposal] = []
        for draft in drafts:
            proposal = self._evaluate_draft(
                draft,
                evidence=evidence,
                facts=facts,
                gaps=gaps,
                conflicts=conflicts,
                provenance=provenance,
                patient_id=patient_id,
                encounter_id=encounter_id,
                correlation_id=correlation_id,
                created_by_id=current_user.id,
            )
            if proposal is not None:
                persisted.append(proposal)

        logger.info(
            "clinical proposals generated (count=%s, dropped=%s)",
            len(persisted),
            len(drafts) - len(persisted),
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.CLINICAL_PROPOSAL_GENERATED.value,
            entity_type="patient",
            entity_id=patient_id,
            metadata={
                "encounter_id": str(encounter_id) if encounter_id else None,
                "proposal_count": len(persisted),
                "dropped_count": len(drafts) - len(persisted),
                "proposal_ids": [str(item.id) for item in persisted],
                "assertion_lexicon_version": ASSERTION_LEXICON_VERSION,
                "correlation_id": correlation_id,
                # Counts and identifiers only - never proposal content.
            },
        )
        return tuple(persisted)

    # -- internals ------------------------------------------------------

    def _evaluate_draft(
        self,
        draft: ProposalDraft,
        *,
        evidence: FactEvidence,
        facts: tuple[HistoricalFact, ...],
        gaps: tuple[InformationGap, ...],
        conflicts: tuple[SummaryConflict, ...],
        provenance: ProposalProvenance,
        patient_id: uuid.UUID,
        encounter_id: uuid.UUID | None,
        correlation_id: str | None,
        created_by_id: uuid.UUID,
    ) -> ClinicalProposal | None:
        # 1. Structural + safety. A violation is generation-level: raise.
        kind = self._safety.validate_kind(draft.kind)
        action = self._safety.validate_action(draft.action)
        rationale = self._safety.validate_rationale(draft.rationale)
        if not self._safety.rationale_is_safe(rationale):
            # AUD-042: the rationale used to bypass every check. A directive in it
            # drops this one proposal; the advisory action alone is not enough.
            logger.info("proposal dropped (reason=directive_rationale)")
            return None

        # 2. Grounding. Absence of support simply drops this proposal.
        grounding: GroundingResult = self._grounder.ground(
            draft, evidence=evidence, gaps=gaps, conflicts=conflicts, facts=facts
        )
        if not grounding.is_supported:
            logger.info(
                "proposal dropped (verdict=%s, reason=%s)",
                grounding.verdict.value,
                grounding.reason.value,
            )
            return None

        proposal = ClinicalProposal(
            id=uuid.uuid4(),
            patient_id=patient_id,
            encounter_id=encounter_id,
            version=1,
            kind=kind,
            action=action,
            rationale=rationale,
            grounding_verdict=grounding.verdict,
            grounding_reason=grounding.reason,
            evidence=grounding.evidence,
            evidence_refs=grounding.evidence_refs,
            conflicts=grounding.conflicts,
            gaps=grounding.gaps,
            status=ProposalStatus.PROPOSED,
            proposer=provenance,
            correlation_id=correlation_id,
            created_by_id=created_by_id,
            created_at=datetime.now(UTC),
        )
        self._proposals.create(
            proposal_id=proposal.id,
            patient_id=proposal.patient_id,
            encounter_id=proposal.encounter_id,
            kind=proposal.kind.value,
            action=proposal.action,
            rationale=proposal.rationale,
            grounding_verdict=proposal.grounding_verdict.value,
            grounding_reason=proposal.grounding_reason.value,
            evidence=[item.model_dump(mode="json") for item in proposal.evidence],
            evidence_refs=list(proposal.evidence_refs),
            conflicts=[item.model_dump(mode="json") for item in proposal.conflicts],
            information_gaps=[item.model_dump(mode="json") for item in proposal.gaps],
            proposer=proposal.proposer.model_dump(mode="json"),
            correlation_id=proposal.correlation_id,
            created_by_id=proposal.created_by_id,
        )
        return proposal

    def _collect(
        self, history: PatientHistory
    ) -> tuple[
        tuple[HistoricalFact, ...],
        tuple[InformationGap, ...],
        tuple[SummaryConflict, ...],
        FactEvidence,
    ]:
        """Bounded, already-authorized evidence, analyzed deterministically."""

        facts = (
            *history.medications,
            *history.allergies,
            *history.investigations,
            *history.documented_diagnoses,
        )
        grouped = self._normalizer.normalize(facts)
        conflicts = self._conflicts.analyze(grouped)
        missing = tuple(group for group in _RECORD_GAP_GROUPS if group not in grouped)
        gaps = self._gaps.analyze(fields=(), known={}, asked=(), declines=(), record_fields=missing)
        evidence = FactEvidence.from_history(history)
        return facts, gaps, conflicts, evidence
