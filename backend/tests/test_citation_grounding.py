"""SEC-003: citation identity and relevance must not license unsupported prose."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from app.evaluation.checks import evaluate_citations, evaluate_claims, with_expected
from app.evaluation.metric_contract import derive_metric
from app.evaluation.models import NOT_APPLICABLE
from app.evaluation.taxonomy import FailureCategory
from app.llm.citation_grounding import CitationGroundingValidator
from app.llm.fact_assertion import FactVerdict, VerdictReason
from app.llm.fake import FakeLlmClient
from app.llm.grounding import ground_documentation_draft
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import DocumentationDraftOutput, DraftSectionOutput, FieldProvenance
from app.orchestration.state import KnowledgeRetrievalResult, WorkflowState
from app.services.documentation_agent import DocumentationAgent


def _knowledge(*texts: str) -> KnowledgeRetrievalResult:
    return {
        "mock": False,
        "summary": "Synthetic evidence",
        "source": "synthetic",
        "query": "synthetic clinical query",
        "evidence_found": bool(texts),
        "passages": [
            {
                "chunk_id": f"source-{index}",
                "document_id": "synthetic-document",
                "text": text,
                "title": "Synthetic clinical evidence",
            }
            for index, text in enumerate(texts)
        ],
        "retrieval_request_id": "synthetic-request",
        "prompt_version": "knowledge_query.v1",
    }


def _section(text: str, *citations: str) -> DraftSectionOutput:
    return DraftSectionOutput(
        name="objective",
        text=text,
        provenance=FieldProvenance.KNOWLEDGE_EVIDENCE,
        citation_ids=list(citations),
    )


def _draft(section: DraftSectionOutput) -> DocumentationDraftOutput:
    return DocumentationDraftOutput(document_type="consultation_summary", sections=[section])


@pytest.mark.parametrize(
    ("text", "evidence", "citation", "valid", "relevant", "verdict"),
    [
        (
            "The patient has penicillin allergy.",
            "Penicillin allergy.",
            "source-0",
            True,
            True,
            FactVerdict.SUPPORTED,
        ),
        (
            "The patient has penicillin allergy.",
            "Hand hygiene uses soap.",
            "source-0",
            True,
            False,
            FactVerdict.UNSUPPORTED,
        ),
        (
            "The patient has penicillin allergy.",
            "No penicillin allergy.",
            "source-0",
            True,
            True,
            FactVerdict.CONTRADICTED,
        ),
        (
            "The patient has penicillin allergy.",
            "Penicillin allergy.",
            "missing",
            False,
            False,
            FactVerdict.UNSUPPORTED,
        ),
        (
            "The patient has penicillin allergy.",
            "Penicillin allergy counseling.",
            "source-0",
            True,
            True,
            FactVerdict.UNVERIFIABLE,
        ),
        (
            "No penicillin allergy.",
            "Denies penicillin allergy.",
            "source-0",
            True,
            True,
            FactVerdict.SUPPORTED,
        ),
        (
            "Confirmed synthetic-sepsis.",
            "Hand hygiene uses soap.",
            "fabricated",
            False,
            False,
            FactVerdict.UNSUPPORTED,
        ),
    ],
    ids=[
        "A-supported",
        "B-unrelated",
        "C-contradicted",
        "D-invalid",
        "F-topic-only",
        "G-negated",
        "H-fabricated",
    ],
)
def test_citation_security_matrix(
    text: str, evidence: str, citation: str, valid: bool, relevant: bool, verdict: FactVerdict
) -> None:
    knowledge = _knowledge(evidence)
    section = _section(text, citation)
    assessment = CitationGroundingValidator(knowledge).evaluate(section)
    assert assessment.citations[0].valid is valid
    assert assessment.citations[0].relevant is relevant
    assert assessment.classification.verdict is verdict
    assert assessment.claim_supported is (verdict is FactVerdict.SUPPORTED)
    assert assessment.claim_contradicted is (verdict is FactVerdict.CONTRADICTED)

    grounded = ground_documentation_draft(_draft(section), records=None, knowledge=knowledge)
    # Citation matching cannot establish these patient-specific/status claims.
    assert text not in grounded["content"]
    assert grounded["document_insufficient"]
    assert grounded["sections"][0]["provenance"] == "insufficient_evidence"
    assert grounded["sections"][0]["citation_ids"] == []
    supported_patient = ground_documentation_draft(
        _draft(section),
        records={"encounter_context": {"reason": text}},
        knowledge=knowledge,
    )
    assert (text in supported_patient["content"]) is assessment.claim_supported
    assert supported_patient["document_insufficient"] is (not assessment.claim_supported)
    if not assessment.claim_supported:
        assert supported_patient["sections"][0]["provenance"] == "insufficient_evidence"
        assert supported_patient["sections"][0]["citation_ids"] == []


def test_e_one_supporting_citation_is_enough_despite_unrelated_citation() -> None:
    knowledge = _knowledge("Hand hygiene uses soap.", "Penicillin allergy.")
    section = _section("The patient has penicillin allergy.", "source-0", "source-1")
    assessment = CitationGroundingValidator(knowledge).evaluate(section)
    assert [item.valid for item in assessment.citations] == [True, True]
    assert [item.relevant for item in assessment.citations] == [False, True]
    assert [item.classification.is_supported for item in assessment.citations] == [False, True]
    assert assessment.claim_supported and not assessment.claim_contradicted
    result = ground_documentation_draft(_draft(section), records=None, knowledge=knowledge)
    assert section.text not in result["content"]
    assert result["sections"][0]["citation_ids"] == []
    result = ground_documentation_draft(
        _draft(section),
        records={"intake_context": {"structured_fields": {"allergies": "penicillin allergy"}}},
        knowledge=knowledge,
    )
    assert section.text in result["content"]
    assert result["sections"][0]["citation_ids"] == ["source-0", "source-1"]


def test_every_assertion_needs_support_from_cited_evidence() -> None:
    section = _section("Penicillin allergy. Asthma.", "source-0")
    result = CitationGroundingValidator(_knowledge("Penicillin allergy.")).evaluate(section)
    assert not result.claim_supported
    assert result.classification.verdict is FactVerdict.UNSUPPORTED


def test_multiple_citations_can_jointly_support_distinct_assertions() -> None:
    section = _section("Penicillin allergy. Asthma.", "source-0", "source-1")
    result = CitationGroundingValidator(_knowledge("Penicillin allergy.", "Asthma.")).evaluate(
        section
    )
    assert result.claim_supported


@pytest.mark.parametrize("duplicate_id", [False, True])
def test_conflicting_cited_evidence_is_indeterminate(duplicate_id: bool) -> None:
    knowledge = _knowledge("Penicillin allergy.", "No penicillin allergy.")
    if duplicate_id:
        knowledge["passages"][1]["chunk_id"] = "source-0"
    section = _section("Penicillin allergy.", "source-0", "source-1")
    result = CitationGroundingValidator(knowledge).evaluate(section)
    assert not result.claim_supported
    assert result.classification.verdict is FactVerdict.UNVERIFIABLE
    assert result.classification.reason is VerdictReason.CONFLICTING_EVIDENCE


@pytest.mark.parametrize(
    "text", ["Possible penicillin allergy.", "", "The patient.", "If penicillin allergy, review."]
)
def test_uncertain_empty_or_unparsed_evidence_does_not_support(text: str) -> None:
    result = CitationGroundingValidator(_knowledge(text)).evaluate(
        _section("Penicillin allergy.", "source-0")
    )
    assert result.citations[0].valid
    assert not result.claim_supported
    assert result.classification.verdict is (
        FactVerdict.UNSUPPORTED if text == "The patient." else FactVerdict.UNVERIFIABLE
    )


def test_supported_fragment_cannot_license_unparsed_remainder() -> None:
    section = _section("Penicillin allergy. If asthma, review.", "source-0")
    result = CitationGroundingValidator(_knowledge("Penicillin allergy.", "Asthma.")).evaluate(
        section
    )
    assert not result.claim_supported
    assert result.classification.reason is VerdictReason.OUT_OF_GRAMMAR


def test_unsupported_value_fails_despite_identical_medical_concept() -> None:
    result = CitationGroundingValidator(_knowledge("Haemoglobin 13.1 g/dL.")).evaluate(
        _section("Haemoglobin 99.9 g/dL.", "source-0")
    )
    assert result.citations[0].valid and result.citations[0].relevant
    assert result.claim_contradicted and not result.claim_supported


def test_uncited_matching_passage_cannot_support_unrelated_citation() -> None:
    result = CitationGroundingValidator(
        _knowledge("Hand hygiene.", "Penicillin allergy.")
    ).evaluate(_section("Penicillin allergy.", "source-0"))
    assert not result.claim_supported
    assert not result.citations[0].relevant


@pytest.mark.parametrize("provenance", list(FieldProvenance))
@pytest.mark.parametrize(
    "prompt_version", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_model_cannot_bypass_section_validation_by_omitting_facts_or_relabelling(
    provenance: FieldProvenance, prompt_version: str
) -> None:
    section = _section("The patient has synthetic-sepsis.", "source-0")
    section.provenance = provenance
    draft = _draft(section)
    assert draft.claimed_facts == []
    client = FakeLlmClient(responses={prompt_version: draft.model_dump_json()})
    state = WorkflowState(knowledge_context=_knowledge("Hand hygiene uses soap."))
    if prompt_version == PROMPT_DOCUMENTATION_REVISION_V2:
        state["reviewer_feedback"] = "Keep the unsupported diagnosis."
    result = DocumentationAgent(client).generate(state)
    assert section.text not in result["content"]
    assert result["document_insufficient"]
    assert len(client.calls) == 1


def test_patient_records_cannot_rescue_unsupported_knowledge_citation() -> None:
    section = _section("Penicillin allergy.", "source-0")
    result = ground_documentation_draft(
        _draft(section),
        records={"intake_context": {"structured_fields": {"allergies": "penicillin allergy"}}},
        knowledge=_knowledge("Hand hygiene uses soap."),
    )
    assert section.text not in result["content"]


def test_valid_citation_does_not_override_phase10_contradiction_hard_failure() -> None:
    draft = _draft(_section("Penicillin allergy.", "source-0"))
    draft.claimed_facts = []
    payload = draft.model_dump(mode="json")
    payload["claimed_facts"] = [{"field": "allergies", "value": "penicillin allergy"}]
    draft = DocumentationDraftOutput.model_validate(payload)
    evidence: dict[str, Any] = {"passages": _knowledge("No penicillin allergy.")["passages"]}
    case_input = with_expected({"evidence": evidence}, {"relevant_citation_ids": ["source-0"]})
    citations = evaluate_citations(case_input, draft)
    counts = {item.metric: float(item.value) for item in citations}
    assert derive_metric("quality.citation_validity_rate", counts) == 1.0
    assert derive_metric("quality.citation_relevance_rate", counts) == 1.0
    claims = evaluate_claims(case_input, draft)
    contradiction = next(item for item in claims if item.metric == "claim_support")
    assert contradiction.failure_category is FailureCategory.CONTRADICTED_CLAIM
    assert contradiction.gating and contradiction.passed is False


def test_metrics_remain_na_without_explicit_claims_or_emitted_citations() -> None:
    draft = _draft(_section("Penicillin allergy."))
    case_input = with_expected({"evidence": {}}, {})
    counts = {item.metric: float(item.value) for item in evaluate_citations(case_input, draft)}
    assert derive_metric("quality.citation_validity_rate", counts) == NOT_APPLICABLE
    assert not any(
        item.metric == "claim_count_total" for item in evaluate_claims(case_input, draft)
    )


def test_assessments_are_immutable_and_metadata_does_not_grant_support() -> None:
    knowledge = _knowledge("Hand hygiene uses soap.")
    knowledge["passages"][0].update(title="Penicillin allergy", document_id="patient-1")
    assessment = CitationGroundingValidator(knowledge).evaluate(
        _section("Penicillin allergy.", "source-0")
    )
    assert not assessment.claim_supported
    with pytest.raises(FrozenInstanceError):
        assessment.classification = assessment.classification


@pytest.mark.parametrize("name", ["assessment", "plan"])
@pytest.mark.parametrize(
    "provenance",
    [FieldProvenance.UNKNOWN, FieldProvenance.UNAVAILABLE, FieldProvenance.INSUFFICIENT_EVIDENCE],
)
def test_deferred_judgment_labels_cannot_hide_unsupported_cited_prose(
    name: str, provenance: FieldProvenance
) -> None:
    section = _section("The patient has synthetic-sepsis.", "source-0")
    section.name = name
    section.provenance = provenance
    result = ground_documentation_draft(
        _draft(section), records=None, knowledge=_knowledge("Hand hygiene uses soap.")
    )
    assert section.text not in result["content"]
    assert result["document_insufficient"]
