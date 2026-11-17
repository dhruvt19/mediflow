"""Citation resolution, topic relevance, and semantic support are separate checks.

Only cited passages can support section prose. Support uses the existing
deterministic assertion cascade, never relevance or lexical similarity alone.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.llm.fact_assertion import (
    FactClassification,
    FactEvidence,
    FactVerdict,
    VerdictReason,
    analyze_text,
    classify_text,
)
from app.llm.schemas import DraftSectionOutput
from app.orchestration.state import KnowledgeRetrievalResult


@dataclass(frozen=True, slots=True)
class CitationAssessment:
    citation_id: str
    valid: bool
    relevant: bool
    classification: FactClassification


@dataclass(frozen=True, slots=True)
class SectionCitationAssessment:
    citations: tuple[CitationAssessment, ...]
    classification: FactClassification

    @property
    def claim_supported(self) -> bool:
        return self.classification.verdict is FactVerdict.SUPPORTED

    @property
    def claim_contradicted(self) -> bool:
        return self.classification.verdict is FactVerdict.CONTRADICTED


def _combine(evidence: Iterable[FactEvidence]) -> FactEvidence:
    items = tuple(evidence)
    return FactEvidence(
        assertions=tuple(assertion for item in items for assertion in item.assertions),
        unparsed=frozenset(concept for item in items for concept in item.unparsed),
        authorized_source_ids=frozenset(),
    )


class CitationGroundingValidator:
    """Index authorized passages once and assess each cited section.

    Any cited source may establish an assertion, but every assertion must be
    established. Cited contradictions are pooled too: existing conflict rules
    remain conservative rather than selecting whichever passage supports prose.
    """

    def __init__(self, knowledge: KnowledgeRetrievalResult | None) -> None:
        passages: dict[str, list[FactEvidence]] = {}
        for passage in (knowledge or {}).get("passages") or []:
            chunk_id = str(passage.get("chunk_id") or "")
            if chunk_id:
                passages.setdefault(chunk_id, []).append(
                    FactEvidence.from_text(str(passage.get("text") or ""))
                )
        # Duplicate IDs never silently overwrite conflicting source text.
        self._passages = {key: _combine(value) for key, value in passages.items()}

    def evaluate(self, section: DraftSectionOutput) -> SectionCitationAssessment:
        analysis = analyze_text(section.text)
        concepts = tuple(unit.concept for unit in analysis.units) + tuple(analysis.unparsed)
        assessments: list[CitationAssessment] = []
        cited_evidence: list[FactEvidence] = []
        for chunk_id in dict.fromkeys(section.citation_ids):
            evidence = self._passages.get(chunk_id)
            if evidence is None:
                assessments.append(
                    CitationAssessment(
                        chunk_id,
                        False,
                        False,
                        FactClassification(
                            FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE
                        ),
                    )
                )
                continue
            cited_evidence.append(evidence)
            evidence_concepts = tuple(item.concept for item in evidence.assertions) + tuple(
                evidence.unparsed
            )
            relevant = any(
                claim.overlaps(source) or claim.canonical == source.canonical
                for claim in concepts
                for source in evidence_concepts
                if not claim.is_field_level and not source.is_field_level
            )
            assessments.append(
                CitationAssessment(chunk_id, True, relevant, classify_text(section.text, evidence))
            )
        classification = (
            classify_text(section.text, _combine(cited_evidence))
            if cited_evidence
            else FactClassification(FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE)
        )
        return SectionCitationAssessment(tuple(assessments), classification)
