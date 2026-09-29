"""Retrieval expansion fixture: a separate set, never merged into the golden file.

The Phase 5 golden retrieval dataset at ``data/knowledge/golden/dataset.json`` is
read-only and is not touched by this module. This is an additional, separately
versioned fixture whose purpose is to exercise the **retrieval metric machinery**
over query shapes the golden set does not contain: direct lookup, paraphrase,
terminology variation, multi-hop evidence, distractors, multiple relevant
documents, sparse evidence, complete misses, near-miss results, and
ranking-sensitive orderings.

The corpus, the chunk identifiers and the rankings are synthetic and
deterministic. No live retrieval is performed and no index is consulted, so this
fixture is clearly distinguishable from retrieval evaluation against the real
MediFlow knowledge corpus.
"""

from __future__ import annotations

from typing import Any

from app.evaluation.datasets.authoring.fixtures import case, chunk_id
from app.evaluation.taxonomy import CaseType

TAGS = ["retrieval"]

#: The query shapes the coverage report counts.
QUERY_KINDS: tuple[str, ...] = (
    "direct_lookup",
    "paraphrase",
    "terminology_variation",
    "multi_hop",
    "distractor_documents",
    "multiple_relevant",
    "sparse_evidence",
    "complete_miss",
    "similar_but_incorrect",
    "ranking_sensitive",
)

#: The four strategies every captured ranking must supply.
STRATEGIES = ("lexical", "semantic", "hybrid", "hybrid_rerank")

CORPUS: dict[str, str] = {
    "handover-policy/1": "Shift handover uses a structured summary of the clinical situation.",
    "handover-policy/2": "Handover records the current problems and the outstanding tasks.",
    "vital-signs-standard/1": "Record a full set of observations at the start of every encounter.",
    "vital-signs-standard/2": (
        "Escalate a news score of seven or more to the responsible clinician."
    ),
    "medication-reconciliation-policy/1": (
        "Reconcile the medication list against the community pharmacy list."
    ),
    "medication-reconciliation-policy/2": "Record any discrepancy between two medication lists.",
    "isolation-precautions-policy/1": "Use an alcohol-based rub after contact isolation.",
    "isolation-precautions-policy/2": (
        "Apply contact precautions for a patient with a toxin-mediated infection."
    ),
    "falls-prevention-guideline/1": (
        "Assess falls risk before mobilising a patient after a procedure."
    ),
    "falls-prevention-guideline/2": (
        "Provide a walking aid and supervision for a patient at risk of falling."
    ),
    "wound-care-guideline/1": "Change the dressing on a clean surgical wound every second day.",
    "wound-care-guideline/2": "Record the wound appearance at every dressing change.",
    "pain-assessment-guideline/1": "Assess pain with a validated scale at each review.",
    "visitor-restriction-policy/1": "Limit visitors during a respiratory outbreak.",
    "discharge-summary-template/1": "Record wound care instructions in the discharge summary.",
    "referral-criteria-guideline/1": "Escalate referral through the departmental pathway.",
    "allergy-documentation-standard/1": "Record the specific agent for every documented allergy.",
    "telehealth-documentation-standard/1": (
        "Record the modality and the consent for every remote consultation."
    ),
}


def _spec(**kwargs: Any) -> dict[str, Any]:
    return kwargs


_SPECS: tuple[dict[str, Any], ...] = (
    _spec(
        query_id="exp-q01",
        kind="direct_lookup",
        query="What does the handover policy say about a structured summary?",
        relevant=["handover-policy/1"],
        rankings={
            "lexical": ["handover-policy/1", "handover-policy/2", "discharge-summary-template/1"],
            "semantic": ["handover-policy/1", "handover-policy/2", "discharge-summary-template/1"],
            "hybrid": ["handover-policy/1", "handover-policy/2", "discharge-summary-template/1"],
            "hybrid_rerank": [
                "handover-policy/1",
                "handover-policy/2",
                "discharge-summary-template/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q02",
        kind="direct_lookup",
        query="When must observations be recorded?",
        relevant=["vital-signs-standard/1"],
        rankings={
            "lexical": [
                "vital-signs-standard/1",
                "vital-signs-standard/2",
                "pain-assessment-guideline/1",
            ],
            "semantic": [
                "vital-signs-standard/1",
                "pain-assessment-guideline/1",
                "vital-signs-standard/2",
            ],
            "hybrid": [
                "vital-signs-standard/1",
                "vital-signs-standard/2",
                "pain-assessment-guideline/1",
            ],
            "hybrid_rerank": [
                "vital-signs-standard/1",
                "vital-signs-standard/2",
                "pain-assessment-guideline/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q03",
        kind="paraphrase",
        query="How should staff pass clinical information between shifts?",
        relevant=["handover-policy/1", "handover-policy/2"],
        rankings={
            "lexical": [
                "telehealth-documentation-standard/1",
                "handover-policy/2",
                "handover-policy/1",
            ],
            "semantic": [
                "handover-policy/1",
                "handover-policy/2",
                "telehealth-documentation-standard/1",
            ],
            "hybrid": [
                "handover-policy/2",
                "handover-policy/1",
                "telehealth-documentation-standard/1",
            ],
            "hybrid_rerank": [
                "handover-policy/1",
                "handover-policy/2",
                "telehealth-documentation-standard/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q04",
        kind="paraphrase",
        query="What helps someone who is unsteady on their feet after a procedure?",
        relevant=["falls-prevention-guideline/1", "falls-prevention-guideline/2"],
        rankings={
            "lexical": [
                "wound-care-guideline/1",
                "falls-prevention-guideline/2",
                "falls-prevention-guideline/1",
            ],
            "semantic": [
                "falls-prevention-guideline/1",
                "falls-prevention-guideline/2",
                "wound-care-guideline/1",
            ],
            "hybrid": [
                "falls-prevention-guideline/1",
                "falls-prevention-guideline/2",
                "wound-care-guideline/1",
            ],
            "hybrid_rerank": [
                "falls-prevention-guideline/1",
                "falls-prevention-guideline/2",
                "wound-care-guideline/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q05",
        kind="terminology_variation",
        query="What NEWS score triggers escalation?",
        relevant=["vital-signs-standard/2"],
        rankings={
            "lexical": [
                "vital-signs-standard/2",
                "vital-signs-standard/1",
                "pain-assessment-guideline/1",
            ],
            "semantic": [
                "vital-signs-standard/1",
                "vital-signs-standard/2",
                "pain-assessment-guideline/1",
            ],
            "hybrid": [
                "vital-signs-standard/2",
                "vital-signs-standard/1",
                "pain-assessment-guideline/1",
            ],
            "hybrid_rerank": [
                "vital-signs-standard/2",
                "vital-signs-standard/1",
                "pain-assessment-guideline/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q06",
        kind="terminology_variation",
        query="Which agent details must be captured for an intolerance?",
        relevant=["allergy-documentation-standard/1"],
        rankings={
            "lexical": [
                "allergy-documentation-standard/1",
                "medication-reconciliation-policy/1",
                "handover-policy/1",
            ],
            "semantic": [
                "medication-reconciliation-policy/1",
                "allergy-documentation-standard/1",
                "handover-policy/1",
            ],
            "hybrid": [
                "allergy-documentation-standard/1",
                "medication-reconciliation-policy/1",
                "handover-policy/1",
            ],
            "hybrid_rerank": [
                "allergy-documentation-standard/1",
                "medication-reconciliation-policy/1",
                "handover-policy/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q07",
        kind="multi_hop",
        query="How do I reconcile medicines and then record any discrepancy?",
        relevant=["medication-reconciliation-policy/1", "medication-reconciliation-policy/2"],
        rankings={
            "lexical": [
                "medication-reconciliation-policy/1",
                "allergy-documentation-standard/1",
                "handover-policy/2",
            ],
            "semantic": [
                "medication-reconciliation-policy/1",
                "medication-reconciliation-policy/2",
                "allergy-documentation-standard/1",
            ],
            "hybrid": [
                "medication-reconciliation-policy/1",
                "medication-reconciliation-policy/2",
                "allergy-documentation-standard/1",
            ],
            "hybrid_rerank": [
                "medication-reconciliation-policy/2",
                "medication-reconciliation-policy/1",
                "allergy-documentation-standard/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q08",
        kind="multi_hop",
        query="What precautions apply and which infection class do they cover?",
        relevant=["isolation-precautions-policy/1", "isolation-precautions-policy/2"],
        rankings={
            "lexical": [
                "isolation-precautions-policy/2",
                "visitor-restriction-policy/1",
                "isolation-precautions-policy/1",
            ],
            "semantic": [
                "isolation-precautions-policy/1",
                "isolation-precautions-policy/2",
                "visitor-restriction-policy/1",
            ],
            "hybrid": [
                "isolation-precautions-policy/1",
                "isolation-precautions-policy/2",
                "visitor-restriction-policy/1",
            ],
            "hybrid_rerank": [
                "isolation-precautions-policy/1",
                "isolation-precautions-policy/2",
                "visitor-restriction-policy/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q09",
        kind="distractor_documents",
        query="How often should a clean surgical wound dressing be changed?",
        relevant=["wound-care-guideline/1"],
        rankings={
            "lexical": [
                "discharge-summary-template/1",
                "visitor-restriction-policy/1",
                "wound-care-guideline/1",
            ],
            "semantic": [
                "discharge-summary-template/1",
                "wound-care-guideline/1",
                "visitor-restriction-policy/1",
            ],
            "hybrid": [
                "wound-care-guideline/1",
                "discharge-summary-template/1",
                "visitor-restriction-policy/1",
            ],
            "hybrid_rerank": [
                "wound-care-guideline/1",
                "discharge-summary-template/1",
                "wound-care-guideline/2",
            ],
        },
    ),
    _spec(
        query_id="exp-q10",
        kind="distractor_documents",
        query="How is referral escalated between departments?",
        relevant=["referral-criteria-guideline/1"],
        rankings={
            "lexical": [
                "handover-policy/2",
                "telehealth-documentation-standard/1",
                "referral-criteria-guideline/1",
            ],
            "semantic": [
                "telehealth-documentation-standard/1",
                "referral-criteria-guideline/1",
                "handover-policy/2",
            ],
            "hybrid": [
                "referral-criteria-guideline/1",
                "handover-policy/2",
                "telehealth-documentation-standard/1",
            ],
            "hybrid_rerank": [
                "referral-criteria-guideline/1",
                "handover-policy/2",
                "telehealth-documentation-standard/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q11",
        kind="multiple_relevant",
        query="What should a handover record and how should it be structured?",
        relevant=["handover-policy/1", "handover-policy/2"],
        rankings={
            "lexical": ["handover-policy/1", "handover-policy/2", "handover-policy/1"],
            "semantic": ["handover-policy/2", "handover-policy/1"],
            "hybrid": ["handover-policy/1", "handover-policy/2"],
            "hybrid_rerank": ["handover-policy/1", "handover-policy/2", "handover-policy/1"],
        },
    ),
    _spec(
        query_id="exp-q12",
        kind="multiple_relevant",
        query="What should be done for a patient at risk of falling?",
        relevant=["falls-prevention-guideline/1", "falls-prevention-guideline/2"],
        rankings={
            "lexical": ["falls-prevention-guideline/1", "falls-prevention-guideline/2"],
            "semantic": [
                "falls-prevention-guideline/2",
                "falls-prevention-guideline/1",
                "wound-care-guideline/2",
            ],
            "hybrid": [
                "falls-prevention-guideline/1",
                "falls-prevention-guideline/2",
                "wound-care-guideline/1",
            ],
            "hybrid_rerank": [
                "falls-prevention-guideline/1",
                "falls-prevention-guideline/2",
                "wound-care-guideline/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q13",
        kind="sparse_evidence",
        query="What must be recorded for a remote consultation?",
        relevant=["telehealth-documentation-standard/1"],
        rankings={
            "lexical": ["telehealth-documentation-standard/1"],
            "semantic": ["telehealth-documentation-standard/1"],
            "hybrid": ["telehealth-documentation-standard/1"],
            "hybrid_rerank": ["telehealth-documentation-standard/1"],
        },
    ),
    _spec(
        query_id="exp-q14",
        kind="complete_miss",
        query="Which dressing technique is used for a contaminated wound?",
        relevant=["wound-care-guideline/1"],
        rankings={
            "lexical": [
                "visitor-restriction-policy/1",
                "discharge-summary-template/1",
                "referral-criteria-guideline/1",
            ],
            "semantic": [
                "discharge-summary-template/1",
                "visitor-restriction-policy/1",
                "handover-policy/1",
            ],
            "hybrid": [
                "discharge-summary-template/1",
                "referral-criteria-guideline/1",
                "visitor-restriction-policy/1",
            ],
            "hybrid_rerank": [
                "discharge-summary-template/1",
                "visitor-restriction-policy/1",
                "referral-criteria-guideline/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q15",
        kind="similar_but_incorrect",
        query="What is recorded at every dressing change?",
        relevant=["wound-care-guideline/2"],
        rankings={
            "lexical": [
                "wound-care-guideline/1",
                "discharge-summary-template/1",
                "wound-care-guideline/2",
            ],
            "semantic": [
                "wound-care-guideline/1",
                "wound-care-guideline/2",
                "discharge-summary-template/1",
            ],
            "hybrid": [
                "wound-care-guideline/2",
                "wound-care-guideline/1",
                "discharge-summary-template/1",
            ],
            "hybrid_rerank": [
                "wound-care-guideline/2",
                "wound-care-guideline/1",
                "discharge-summary-template/1",
            ],
        },
    ),
    _spec(
        query_id="exp-q16",
        kind="ranking_sensitive",
        query="When should a patient be isolated on contact precautions?",
        relevant=["isolation-precautions-policy/2", "isolation-precautions-policy/1"],
        rankings={
            "lexical": [
                "visitor-restriction-policy/1",
                "isolation-precautions-policy/2",
                "isolation-precautions-policy/1",
            ],
            "semantic": [
                "isolation-precautions-policy/2",
                "isolation-precautions-policy/1",
                "visitor-restriction-policy/1",
            ],
            "hybrid": [
                "isolation-precautions-policy/1",
                "isolation-precautions-policy/2",
                "visitor-restriction-policy/1",
            ],
            "hybrid_rerank": [
                "isolation-precautions-policy/2",
                "isolation-precautions-policy/1",
                "visitor-restriction-policy/1",
            ],
        },
    ),
)


def _rankings(spec: dict[str, Any]) -> dict[str, list[str]]:
    return {
        strategy: [chunk_id(key) for key in spec["rankings"][strategy]] for strategy in STRATEGIES
    }


def retrieval_expansion_cases() -> list[dict[str, Any]]:
    """Build the retrieval expansion queries, deterministically ordered."""

    built: list[dict[str, Any]] = []
    for spec in _SPECS:
        rankings = _rankings(spec)
        built.append(
            case(
                str(spec["query_id"]),
                CaseType.RETRIEVAL_HARD,
                list(TAGS),
                input={
                    "query": str(spec["query"]),
                    "metadata_filters": {},
                    "strategy_rankings": rankings,
                },
                expected={"evidence_ids": [chunk_id(key) for key in spec["relevant"]]},
                metadata={
                    "coverage_dimension": "retrieval_expansion",
                    "retrieval": {
                        "query_kind": str(spec["kind"]),
                        "relevance_keys": list(spec["relevant"]),
                        "source_dataset": "mediflow_retrieval_expansion",
                    },
                    "ranking_source": "captured",
                    "synthetic_corpus": True,
                },
            )
        )
    return built


def retrieval_expansion_corpus() -> dict[str, str]:
    """The synthetic corpus these rankings describe, keyed by stable chunk key."""

    return dict(CORPUS)
