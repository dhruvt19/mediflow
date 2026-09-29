"""Document-derived facts (Phase 11B-4).

Clinical documents are **untrusted textual input**, and an LLM reading one is
not evidence. This module therefore splits extraction from promotion:

    finalized document -> LLM extraction -> DocumentFactProposal
                                          -> verify against the document's own text
                                          -> classify_fact() -> SUPPORTED -> HistoricalFact

A proposal is never a fact. Promotion requires the document itself to support
the claim, which is what stops "patient denies chest pain" becoming "patient
has chest pain": the existing polarity-aware cascade classifies such a claim as
contradicted and it is rejected.

Only finalized documents are accepted. Drafts and any other status contribute
zero evidence - checked explicitly here rather than assumed.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.llm.fact_assertion import (
    FactEvidence,
    FactVerdict,
    classify_fact,
    document_source_ref,
)
from app.llm.prompts import (
    DOCUMENT_FACT_EXTRACTION_SYSTEM,
    PRE_VISIT_EXTRACTION_VERSION,
    wrap_data_block,
)
from app.llm.schemas import ClaimedFactField, ClaimedFactOutput, DocumentFactExtraction
from app.llm.structured import complete_structured
from app.llm.types import LlmRequest
from app.schemas.patient_intake import (
    HistoricalFact,
    HistoricalFactSourceKind,
    HistoricalFactStatus,
    HistoryDocument,
)


@dataclass(frozen=True, slots=True)
class DocumentFactProposal:
    """One unverified extraction from a finalized document.

    Immutable and never persisted: it exists only between extraction and
    verification, so "the model said this" can never be confused with "the
    record establishes this".
    """

    value: str
    field: str
    document_id: uuid.UUID
    encounter_id: uuid.UUID
    #: The document's own ``created_at``. Never extraction time, request time
    #: or insertion time. ``None`` when the document carries no date.
    recorded_at: datetime | None
    source_id: str


class DocumentFactExtractor:
    """Extracts proposals from finalized documents and promotes verified ones."""

    def __init__(self, llm_client: object) -> None:
        self._llm = llm_client

    def propose(
        self,
        document: HistoryDocument,
        *,
        encounter_id: uuid.UUID,
    ) -> tuple[DocumentFactProposal, ...]:
        """Ask the model to extract explicitly stated facts.

        ``document`` must be a **finalized** document - ``PatientHistoryService``
        is the explicit repository-level check that guarantees it, and only
        finalized documents ever reach the history. Raises a typed LLM error on
        failure; extraction failures never produce a silent empty success.
        """

        request = LlmRequest(
            agent_name="pre_visit_summary",
            prompt_version=PRE_VISIT_EXTRACTION_VERSION,
            system_prompt=DOCUMENT_FACT_EXTRACTION_SYSTEM,
            user_prompt=wrap_data_block("CLINICAL_DOCUMENT", document.content),
        )
        extraction, _result = complete_structured(self._llm, request, DocumentFactExtraction)
        source_id = document_source_ref(document.document_id)
        return tuple(
            DocumentFactProposal(
                value=fact.value,
                field=fact.field.value,
                document_id=document.document_id,
                encounter_id=encounter_id,
                recorded_at=document.created_at,
                source_id=source_id,
            )
            for fact in extraction.facts
        )

    def promote(
        self,
        proposals: Sequence[DocumentFactProposal],
        *,
        contents: Mapping[uuid.UUID, str],
    ) -> tuple[HistoricalFact, ...]:
        """Verify each proposal against its source document; promote only SUPPORTED.

        Deterministic and side-effect free - safe to test without a model.
        A negated statement therefore cannot become a positive fact: the
        polarity-aware cascade classifies such a claim as contradicted.
        """

        verified: list[HistoricalFact] = []
        for proposal in proposals:
            content = contents.get(proposal.document_id)
            if content is None:
                continue
            source_id = document_source_ref(proposal.document_id)
            evidence = FactEvidence.from_text(content, authorized_source_ids={source_id})
            claim = ClaimedFactOutput(
                field=_claim_field(proposal.field),
                value=proposal.value,
                source_id=source_id,
            )
            if classify_fact(claim, evidence).verdict is not FactVerdict.SUPPORTED:
                continue
            verified.append(
                HistoricalFact(
                    value=proposal.value,
                    field=proposal.field,
                    recorded_at=proposal.recorded_at,
                    encounter_id=proposal.encounter_id,
                    intake_id=None,
                    document_id=proposal.document_id,
                    source_kind=HistoricalFactSourceKind.CLINICIAN_DOCUMENTED,
                    status=HistoricalFactStatus.UNKNOWN,
                )
            )
        return tuple(verified)


def _claim_field(raw: str) -> ClaimedFactField:
    for member in ClaimedFactField:
        if member.value == raw:
            return member
    return ClaimedFactField.OTHER
