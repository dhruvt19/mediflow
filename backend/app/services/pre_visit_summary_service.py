"""Pre-visit clinical context & summary workflow (Phase 11B).

Orchestration only - every stage is a small, single-responsibility component:

    authorize -> retrieve (bounded) -> normalize -> assemble evidence
              -> conflict analysis -> gap analysis -> LLM generation
              -> claim validation -> persist (immutable)

Rules this service enforces:

* **authorize before read** - never retrieve then decide;
* the LLM is handed only evidence the caller was already authorized to see,
  and its output never becomes a fact without passing ``classify_fact``;
* the deterministic context (facts, conflicts, gaps, bounds) is produced
  whether or not the model is available;
* a timed-out or malformed generation leaves **no** row, and a provider outage
  degrades to a persisted summary with ``generation_status = degraded``;
* rows are append-only: regeneration creates a new row, never a mutation.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import (
    LlmFatalProviderError,
    LlmNotConfiguredError,
    LlmProviderError,
    LlmSchemaError,
    LlmTimeoutError,
    PatientNotFoundError,
    PreVisitSummaryNotFoundError,
)
from app.core.logging import get_logger
from app.llm.assertion_lexicon import ASSERTION_LEXICON_VERSION
from app.llm.fact_assertion import FactEvidence
from app.llm.schemas import DraftSectionOutput
from app.llm.types import GenerationProvenance
from app.models.enums import AuditAction
from app.models.pre_visit_summary import PreVisitSummary as PreVisitSummaryRecord
from app.models.user import User
from app.repositories.pre_visit_summary_repository import PreVisitSummaryRepository
from app.schemas.patient_intake import HistoricalFact, PatientHistory
from app.schemas.pre_visit_summary import (
    GenerationStatus,
    HistoryBounds,
    InformationGap,
    PreVisitSummary,
    PreVisitSummaryPayload,
    PreVisitSummaryRequest,
    PreVisitSummarySection,
    SummaryClaim,
    SummaryConflict,
)
from app.services.audit_service import AuditService
from app.services.document_fact_extractor import DocumentFactExtractor
from app.services.encounter_reference import require_patient_encounter
from app.services.intake_questioning import PLAN_FIELDS
from app.services.patient_access import PatientAccessService
from app.services.patient_history_service import PatientHistoryService
from app.services.pre_visit_analysis import (
    ConflictAnalyzer,
    HistoricalFactNormalizer,
    InformationGapAnalyzer,
    SummaryClaimValidator,
)
from app.services.pre_visit_summary_generator import (
    PreVisitSummaryGenerator,
    render_evidence_payload,
)

logger = get_logger(__name__)

#: Provider outages are "degraded": nothing is pending, so hand back the
#: complete deterministic context. Timeouts and malformed output are "failed"
#: and persist nothing, so a retry is unambiguous.
_DEGRADES = (LlmNotConfiguredError, LlmProviderError, LlmFatalProviderError)


@dataclass(frozen=True)
class _GroundedNarrative:
    """Narrative sections that survived grounding, and how many sentences did not."""

    sections: tuple[PreVisitSummarySection, ...] = ()
    withheld: int = 0

    @property
    def narrative(self) -> str | None:
        return "\n\n".join(section.text for section in self.sections) or None


class PreVisitSummaryService:
    """Use cases for pre-visit clinical context and summaries.

    NOTE ON TRANSACTION BOUNDARIES: mutating methods do not ``commit()``. The
    commit is owned by the caller's outer boundary (``IdempotencyService.run``),
    so the idempotency placeholder, the summary row and the audit events commit
    - or roll back - as one atomic unit. A failed generation can therefore never
    leave a partial row.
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
        generator: PreVisitSummaryGenerator | None = None,
        extractor: DocumentFactExtractor | None = None,
    ) -> None:
        self._session = session
        self._summaries = PreVisitSummaryRepository(session)
        self._audit = AuditService(session)
        self._access = access or PatientAccessService(session)
        self._history = history or PatientHistoryService(session)
        self._normalizer = HistoricalFactNormalizer()
        self._conflicts = ConflictAnalyzer()
        self._gaps = InformationGapAnalyzer()
        self._validator = SummaryClaimValidator()
        self._generator = generator
        self._extractor = extractor

    def may_read_patient(self, patient_id: uuid.UUID, *, current_user: User) -> bool:
        """Whether ``current_user`` may read this patient (same policy as ``generate``)."""
        return self._access.may_read(patient_id, current_user=current_user)

    # -- generation -----------------------------------------------------

    def generate(
        self,
        request: PreVisitSummaryRequest,
        *,
        current_user: User,
        correlation_id: str | None = None,
        known_information: dict[str, object] | None = None,
        asked: tuple[str, ...] = (),
        declines: tuple[dict[str, object], ...] = (),
    ) -> PreVisitSummary:
        """Build and persist one pre-visit summary.

        ``known_information`` / ``asked`` / ``declines`` come from the patient's
        intake session when the caller supplied one; they are only used to
        derive information gaps and are never mutated here.
        """

        if not self._access.may_read(request.patient_id, current_user=current_user):
            # Same 404 as "does not exist": no existence signal.
            raise PatientNotFoundError()
        require_patient_encounter(
            self._session, request.encounter_id, patient_id=request.patient_id
        )

        history = self._history.get_history(
            request.patient_id,
            current_user=current_user,
            encounter_limit=request.encounter_limit,
            created_from=request.created_from,
            created_to=request.created_to,
        )

        facts = self._collect_facts(history)
        grouped = self._normalizer.normalize(facts)
        evidence = FactEvidence.from_history(history)
        conflicts = self._conflicts.analyze(grouped)
        gaps = self._derive_gaps(grouped, known_information, asked, declines)
        bounds = HistoryBounds(
            encounter_limit=history.encounter_limit,
            document_limit_per_encounter=history.document_limit_per_encounter,
            encounters_truncated=history.encounters_truncated,
            created_from=history.created_from,
            created_to=history.created_to,
            retrieved_at=history.retrieved_at,
        )

        claims: tuple[SummaryClaim, ...] = ()
        dropped: tuple[SummaryClaim, ...] = ()
        grounded = _GroundedNarrative()
        status = GenerationStatus.DEGRADED
        prompt_version: str | None = None
        provenance: GenerationProvenance | None = None

        if self._generator is None:
            logger.info("pre-visit generation degraded (generator not configured)")
        else:
            payload_text = render_evidence_payload(
                facts=self._all_facts(grouped),
                conflicts=conflicts,
                gaps=gaps,
                bounds=bounds,
                has_history=history.has_history,
            )
            prompt_version = self._generator.prompt_version
            try:
                draft = self._generator.generate(evidence_payload=payload_text)
            except (LlmTimeoutError, LlmSchemaError):
                # The request did not complete: persist nothing and surface a
                # typed error so a retry is unambiguous (a partial row would
                # make it ambiguous).
                raise
            except _DEGRADES as exc:
                logger.warning("pre-visit generation degraded (error_class=%s)", type(exc).__name__)
            else:
                claims, dropped = self._validator.validate(
                    draft.claimed_facts,
                    evidence=evidence,
                    facts=self._all_facts(grouped),
                    conflicted_fields=tuple(item.field for item in conflicts),
                )
                grounded = self._ground_sections(
                    draft.sections, evidence=evidence, grouped=grouped, conflicts=conflicts
                )
                status = GenerationStatus.GENERATED
                provenance = getattr(self._generator, "last_provenance", None)

        if status is not GenerationStatus.GENERATED and dropped:
            self._audit.record(
                actor_id=current_user.id,
                action=AuditAction.PRE_VISIT_SUMMARY_VALIDATION_FAILED.value,
                entity_type="patient",
                entity_id=request.patient_id,
                metadata={"dropped_claim_count": len(dropped)},
            )

        payload = PreVisitSummaryPayload(
            generation_status=status,
            narrative=grounded.narrative,
            sections=grounded.sections,
            claims=claims,
            dropped_claims=dropped,
            conflicts=conflicts,
            gaps=gaps,
            facts=tuple(self._all_facts(grouped)),
            has_history=history.has_history,
            history_bounds=bounds,
            withheld_narrative_sentences=grounded.withheld,
        )
        record = self._summaries.create(
            patient_id=request.patient_id,
            encounter_id=request.encounter_id,
            version=self._summaries.next_version(patient_id=request.patient_id),
            generation_status=status.value,
            payload=payload.model_dump(mode="json"),
            # A degraded summary still records the prompt version it attempted.
            provenance=provenance
            or GenerationProvenance(
                provider=None, model=None, prompt_version=prompt_version, prompt_sha256=None
            ),
            assertion_lexicon_version=ASSERTION_LEXICON_VERSION,
            correlation_id=correlation_id,
            created_by_id=current_user.id,
        )
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PRE_VISIT_SUMMARY_GENERATED.value
            if status is GenerationStatus.GENERATED
            else AuditAction.PRE_VISIT_SUMMARY_DEGRADED.value,
            entity_type="patient",
            entity_id=request.patient_id,
            metadata={
                "summary_id": str(record.id),
                "generation_status": status.value,
                "claim_count": len(claims),
                "dropped_claim_count": len(dropped),
                "conflict_count": len(conflicts),
                "gap_count": len(gaps),
                "correlation_id": correlation_id,
            },
        )
        logger.info(
            "pre-visit summary generated (summary_id=%s, patient_id=%s, status=%s)",
            record.id,
            request.patient_id,
            status.value,
        )
        return self._to_view(record)

    # -- reads ----------------------------------------------------------

    def get_summary(self, summary_id: uuid.UUID, *, current_user: User) -> PreVisitSummary:
        record = self._summaries.get_by_id(summary_id)
        if record is None or not self._access.may_read(
            record.patient_id, current_user=current_user
        ):
            # Identical 404 for "does not exist" and "not yours".
            raise PreVisitSummaryNotFoundError()
        self._audit.record(
            actor_id=current_user.id,
            action=AuditAction.PRE_VISIT_SUMMARY_ACCESSED.value,
            entity_type="patient",
            entity_id=record.patient_id,
            metadata={"summary_id": str(record.id)},
        )
        return self._to_view(record)

    def list_summaries(
        self,
        patient_id: uuid.UUID,
        *,
        current_user: User,
        limit: int,
        offset: int,
    ) -> tuple[list[PreVisitSummary], int]:
        if not self._access.may_read(patient_id, current_user=current_user):
            raise PreVisitSummaryNotFoundError()
        records, total = self._summaries.list_for_patient(
            patient_id=patient_id, limit=limit, offset=offset
        )
        return [self._to_view(record) for record in records], total

    # -- internals ------------------------------------------------------

    def _collect_facts(self, history: PatientHistory) -> list[HistoricalFact]:
        """Authoritative facts from intake fields, plus verified document facts.

        Document extraction is best-effort: a provider failure there only means
        no document-derived facts, never a fabricated one. The deterministic
        intake-derived facts stand either way.
        """

        facts: list[HistoricalFact] = [
            *history.medications,
            *history.allergies,
            *history.investigations,
            *history.documented_diagnoses,
        ]
        if self._extractor is None:
            return facts

        for item in history.prior_encounters:
            contents = {document.document_id: document.content for document in item.documents}
            for document in item.documents:
                try:
                    proposals = self._extractor.propose(document, encounter_id=item.encounter_id)
                except _DEGRADES as exc:
                    logger.warning(
                        "document fact extraction degraded (error_class=%s)",
                        type(exc).__name__,
                    )
                    continue
                facts.extend(self._extractor.promote(proposals, contents=contents))
        return facts

    def _derive_gaps(
        self,
        grouped: dict[str, Any],
        known_information: dict[str, object] | None,
        asked: tuple[str, ...],
        declines: tuple[dict[str, object], ...],
    ) -> tuple[InformationGap, ...]:
        record_fields = [
            group
            for group in ("medications", "allergies", "investigations")
            if group not in grouped
        ]
        return self._gaps.analyze(
            fields=tuple(sorted(PLAN_FIELDS)),
            known=known_information or {},
            asked=asked,
            declines=declines,
            record_fields=tuple(record_fields),
        )

    def _all_facts(self, grouped: dict[str, Any]) -> tuple[HistoricalFact, ...]:
        merged: list[HistoricalFact] = []
        for items in grouped.values():
            merged.extend(items)
        return tuple(merged)

    def _ground_sections(
        self,
        sections: Sequence[DraftSectionOutput],
        *,
        evidence: FactEvidence,
        grouped: dict[str, Any],
        conflicts: Sequence[SummaryConflict],
    ) -> _GroundedNarrative:
        """Keep only narrative sentences the record supports (AUD-010)."""
        facts = self._all_facts(grouped)
        conflicted = tuple(item.field for item in conflicts)
        kept: list[PreVisitSummarySection] = []
        withheld = 0
        for section in sections:
            text, removed = self._validator.ground_narrative(
                section.text, evidence=evidence, facts=facts, conflicted_fields=conflicted
            )
            withheld += removed
            if text:
                kept.append(
                    PreVisitSummarySection(
                        name=section.name,
                        text=text,
                        provenance=section.provenance,
                        citation_ids=tuple(section.citation_ids),
                        patient_source_ids=tuple(section.patient_source_ids),
                    )
                )
        return _GroundedNarrative(sections=tuple(kept), withheld=withheld)

    @staticmethod
    def _to_view(record: PreVisitSummaryRecord) -> PreVisitSummary:
        return PreVisitSummary(
            id=record.id,
            patient_id=record.patient_id,
            encounter_id=record.encounter_id,
            version=record.version,
            payload=PreVisitSummaryPayload.model_validate(record.payload),
            prompt_version=record.prompt_version,
            llm_provider=record.llm_provider,
            llm_model=record.llm_model,
            prompt_sha256=record.prompt_sha256,
            assertion_lexicon_version=record.assertion_lexicon_version,
            correlation_id=record.correlation_id,
            created_by_id=record.created_by_id,
            created_at=record.created_at,
        )
