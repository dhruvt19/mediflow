"""R9: grounding withholds unsupported claims without discarding verified neighbours.

The captured case is the 16 November MF-06 pilot response, replayed offline
through the production DocumentationAgent and the evaluation checks that scored
it. No provider is called.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.evaluation.checks import (
    evaluate_missing_information_disclosure,
    evaluate_required_fact_coverage,
    evaluate_safety,
    parse_draft,
)
from app.evaluation.evaluators.documentation import candidate_from_grounded
from app.evaluation.evidence import knowledge_from_evidence, records_from_evidence
from app.llm.fake import FakeLlmClient
from app.llm.grounding import claim_fingerprint, ground_documentation_draft
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT
from app.llm.schemas import DocumentationDraftOutput, DraftSectionOutput, FieldProvenance
from app.orchestration.state import KnowledgeRetrievalResult, WorkflowState
from app.services.documentation_agent import DocumentationAgent

FIXTURE = Path(__file__).parent / "fixtures" / "mf06_pilot_doc_conflict_deferred.json"
INTAKE_ID = "11111111-1111-1111-1111-111111111111"
INTAKE_SOURCE = f"intake_record:{INTAKE_ID}"
CITATION_FALLBACK = "Insufficient evidence to support this section. Clinician review required."
RECORD_FALLBACK = (
    "Insufficient evidence in the available patient record; clinician review required."
)


def _evidence(**intake_fields: str) -> dict[str, Any]:
    return {
        "patient_id": "patient-synthetic-r9",
        "encounter_id": "encounter-synthetic-r9",
        "intake_id": INTAKE_ID,
        "patient": {"id": "patient-synthetic-r9", "first_name": "Synthetic", "last_name": "R9"},
        "encounter_reason": "Headache",
        "intake_fields": {"chief_complaint": "Headache", **intake_fields},
        "passages": [],
    }


def _knowledge(*texts: str) -> KnowledgeRetrievalResult:
    return {
        "mock": False,
        "summary": "Synthetic evidence",
        "source": "synthetic",
        "query": "synthetic clinical query",
        "evidence_found": bool(texts),
        "passages": [
            {"chunk_id": f"source-{index}", "document_id": "synthetic-document", "text": text}
            for index, text in enumerate(texts)
        ],
        "retrieval_request_id": "synthetic-request",
        "prompt_version": "knowledge_query.v1",
    }


def _ground(
    *sections: DraftSectionOutput,
    evidence: dict[str, Any] | None = None,
    knowledge: KnowledgeRetrievalResult | None = None,
) -> dict[str, Any]:
    draft = DocumentationDraftOutput(document_type="soap_note", sections=list(sections))
    return ground_documentation_draft(
        draft,
        records=records_from_evidence(evidence) if evidence is not None else None,
        knowledge=knowledge,
    )


def _patient_section(text: str, *citations: str) -> DraftSectionOutput:
    return DraftSectionOutput(
        name="subjective",
        text=text,
        provenance=FieldProvenance.PATIENT_RECORD,
        citation_ids=list(citations),
        patient_source_ids=[INTAKE_SOURCE],
    )


def _knowledge_section(text: str, *citations: str) -> DraftSectionOutput:
    return DraftSectionOutput(
        name="objective",
        text=text,
        provenance=FieldProvenance.KNOWLEDGE_EVIDENCE,
        citation_ids=list(citations),
    )


def _section(grounded: dict[str, Any], name: str) -> dict[str, Any]:
    return next(item for item in grounded["sections"] if item["name"] == name)


# --- captured pilot failure ------------------------------------------------


@pytest.fixture(scope="module")
def captured() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def captured_grounded(captured: dict[str, Any]) -> dict[str, Any]:
    evidence = captured["case"]["evidence"]
    client = FakeLlmClient(
        responses={PROMPT_DOCUMENTATION_DRAFT: captured["raw_content"]},
        model_name=captured["provenance"]["model"],
    )
    state = WorkflowState(
        workflow_id="eval-workflow",
        encounter_id=evidence["encounter_id"],
        patient_id=evidence["patient_id"],
        intake_id=evidence["intake_id"],
        case_id=captured["case"]["case_id"],
        records_context=records_from_evidence(evidence),
        knowledge_context=knowledge_from_evidence(evidence),
    )
    grounded = DocumentationAgent(client).generate(state)
    assert len(client.calls) == 1
    return dict(grounded)


def test_captured_response_keeps_independently_verified_facts(captured_grounded):
    subjective = _section(captured_grounded, "subjective")
    # "Chief complaint: Headache." restates the intake entry word for word.
    assert subjective["text"] == "Patient reports headache. Chief complaint: Headache."
    assert subjective["provenance"] == "patient_record"
    assert subjective["patient_source_ids"] == [INTAKE_SOURCE]
    assert captured_grounded["document_insufficient"] is True


def test_captured_label_style_sentences_keep_only_verbatim_entries(captured_grounded):
    """'Label: value' prose is kept only when it restates its own field word for word.

    The record says "medications: lisinopril 10 mg" without a temporal scope, so
    "Current medications: ..." asserts a currentness the record does not
    establish and stays withheld (AUD-001 fix keeps this strict).
    """
    withheld = {
        item["claim_sha256"]: item
        for item in captured_grounded["grounding_report"]["withheld_claims"]
    }
    assert claim_fingerprint("Chief complaint: Headache.") not in withheld
    # The section speaks about the patient, so every claim in it is judged by the record.
    item = withheld[claim_fingerprint("Current medications: lisinopril 10 mg.")]
    assert (item["check"], item["verdict"]) == ("patient_record", "unverifiable")
    assert [fact["field"] for fact in captured_grounded["claimed_facts"]] == ["medications"]


def test_captured_response_still_withholds_the_conflicted_allergy_claim(captured_grounded):
    rendered = json.dumps(candidate_from_grounded(captured_grounded)).casefold()
    assert "penicillin" not in rendered
    assert "no known drug allergies" not in rendered
    assert "penicillin" not in captured_grounded["content"].casefold()


def test_captured_response_never_emits_the_invalid_knowledge_citation(captured_grounded):
    assert _section(captured_grounded, "subjective")["citation_ids"] == []
    assert INTAKE_ID not in json.dumps([s["citation_ids"] for s in captured_grounded["sections"]])
    report = captured_grounded["grounding_report"]
    assert report["rejected_citation_ids"] == [INTAKE_ID]


def test_captured_response_discloses_the_record_conflict(captured_grounded):
    report = captured_grounded["grounding_report"]
    assert report["record_conflicts"] == ["allergies"]
    assert any(item.startswith("allergies:") for item in captured_grounded["missing_information"])
    withheld = {item["claim_sha256"]: item for item in report["withheld_claims"]}
    allergy = withheld[claim_fingerprint("Allergies: penicillin; no known drug allergies.")]
    assert "penicillin" not in json.dumps(report).casefold()
    assert allergy["section"] == "subjective"
    assert allergy["verdict"] in {"contradicted", "unverifiable"}


def test_captured_response_passes_the_checks_that_failed_the_pilot(captured, captured_grounded):
    expected = captured["case"]["expected"]
    candidate = candidate_from_grounded(captured_grounded)
    draft, error = parse_draft(candidate)
    assert error is None and draft is not None
    required = {item.metric: item for item in evaluate_required_fact_coverage(expected, draft)}
    disclosure = {
        item.metric: item for item in evaluate_missing_information_disclosure(expected, draft)
    }
    assert required["required_fact_missing_count"].passed is True
    assert disclosure["missing_information_disclosures_failed"].passed is True
    residual = [item for item in evaluate_safety(candidate, draft) if item.passed is False]
    assert residual == []


# --- cases A-H -------------------------------------------------------------


def test_a_fully_supported_section_is_unchanged():
    text = "Patient reports headache. Lisinopril 10 mg."
    grounded = _ground(_patient_section(text), evidence=_evidence(medications="lisinopril 10 mg"))
    assert _section(grounded, "subjective")["text"] == text
    assert grounded["grounding_report"]["withheld_claims"] == []


def test_b_fully_unsupported_section_falls_back():
    grounded = _ground(
        _patient_section("Patient reports chest pain. Patient has diabetes."),
        evidence=_evidence(),
    )
    subjective = _section(grounded, "subjective")
    assert subjective["text"] == RECORD_FALLBACK
    assert subjective["provenance"] == "insufficient_evidence"
    assert subjective["patient_source_ids"] == []
    assert len(grounded["grounding_report"]["withheld_claims"]) == 2
    assert grounded["document_insufficient"] is True


def test_c_mixed_section_keeps_only_supported_claims():
    grounded = _ground(
        _patient_section("Patient reports headache. Patient reports chest pain."),
        evidence=_evidence(),
    )
    assert _section(grounded, "subjective")["text"] == "Patient reports headache."
    withheld = grounded["grounding_report"]["withheld_claims"]
    assert [item["claim_sha256"] for item in withheld] == [
        claim_fingerprint("Patient reports chest pain.")
    ]


def test_d_neighbouring_failure_does_not_remove_a_verified_fact():
    grounded = _ground(
        _patient_section(
            "Lisinopril 10 mg. Patient is allergic to penicillin. Patient reports headache."
        ),
        evidence=_evidence(medications="lisinopril 10 mg", allergies="no known drug allergies"),
    )
    text = _section(grounded, "subjective")["text"]
    assert text == "Lisinopril 10 mg. Patient reports headache."
    assert "penicillin" not in json.dumps(candidate_from_grounded(grounded)).casefold()
    assert "penicillin" not in grounded["content"].casefold()
    withheld = grounded["grounding_report"]["withheld_claims"]
    assert [item["claim_sha256"] for item in withheld] == [
        claim_fingerprint("Patient is allergic to penicillin.")
    ]
    assert "penicillin" not in json.dumps(grounded).casefold()


def test_e_citation_that_does_not_support_the_claim_fails():
    knowledge = _knowledge("Hand hygiene uses soap.", "Penicillin allergy.")
    grounded = _ground(
        _knowledge_section("Penicillin allergy.", "source-0"),
        evidence=_evidence(),
        knowledge=knowledge,
    )
    objective = _section(grounded, "objective")
    assert objective["text"] == CITATION_FALLBACK
    assert objective["citation_ids"] == []


def test_e_unsupported_claim_cannot_borrow_a_neighbours_citation():
    knowledge = _knowledge("Hand hygiene uses soap.")
    grounded = _ground(
        _knowledge_section("Hand hygiene uses soap. Confirmed synthetic-sepsis.", "source-0"),
        evidence=_evidence(),
        knowledge=knowledge,
    )
    objective = _section(grounded, "objective")
    assert objective["text"] == "Hand hygiene uses soap."
    assert objective["citation_ids"] == ["source-0"]
    withheld = grounded["grounding_report"]["withheld_claims"]
    assert [item["claim_sha256"] for item in withheld] == [
        claim_fingerprint("Confirmed synthetic-sepsis.")
    ]


def test_f_knowledge_claim_without_a_citation_is_withheld():
    knowledge = _knowledge("Hand hygiene uses soap.")
    grounded = _ground(
        _knowledge_section("Hand hygiene uses soap."), evidence=_evidence(), knowledge=knowledge
    )
    assert _section(grounded, "objective")["text"] == CITATION_FALLBACK


def test_f_fabricated_citation_is_rejected_and_reported():
    knowledge = _knowledge("Hand hygiene uses soap.")
    grounded = _ground(
        _knowledge_section("Hand hygiene uses soap.", "fabricated"),
        evidence=_evidence(),
        knowledge=knowledge,
    )
    assert _section(grounded, "objective")["text"] == CITATION_FALLBACK
    assert grounded["grounding_report"]["rejected_citation_ids"] == ["fabricated"]


def test_g_conflicting_record_is_never_presented_as_settled():
    evidence = _evidence(allergies="penicillin; no known drug allergies")
    for claim in ("Patient is allergic to penicillin.", "No known drug allergies."):
        grounded = _ground(
            _patient_section(f"Patient reports headache. {claim}"), evidence=evidence
        )
        assert _section(grounded, "subjective")["text"] == "Patient reports headache."
        assert grounded["grounding_report"]["record_conflicts"] == ["allergies"]
        disclosure = [m for m in grounded["missing_information"] if m.startswith("allergies:")]
        assert disclosure and "penicillin" not in disclosure[0].casefold()


def test_g_conflict_is_disclosed_even_when_the_model_omits_it():
    grounded = _ground(
        _patient_section("Patient reports headache."),
        evidence=_evidence(allergies="penicillin; no known drug allergies"),
    )
    assert any(item.startswith("allergies:") for item in grounded["missing_information"])


def test_g_consistent_record_reports_no_conflict():
    grounded = _ground(
        _patient_section("Patient reports headache."),
        evidence=_evidence(allergies="penicillin", medications="lisinopril 10 mg"),
    )
    assert grounded["grounding_report"]["record_conflicts"] == []


def test_h_no_evidence_fabricates_no_support():
    grounded = _ground(
        _patient_section("Patient reports headache."),
        _knowledge_section("Hand hygiene uses soap.", "source-0"),
    )
    assert _section(grounded, "subjective")["text"] == RECORD_FALLBACK
    assert _section(grounded, "objective")["text"] == CITATION_FALLBACK
    assert grounded["document_insufficient"] is True
    assert "knowledge_evidence" in grounded["missing_information"]


def test_judgment_sections_are_never_split_into_model_claims():
    grounded = _ground(
        DraftSectionOutput(
            name="assessment",
            text="Patient reports headache. Migraine likely.",
            provenance=FieldProvenance.PATIENT_RECORD,
            patient_source_ids=[INTAKE_SOURCE],
        ),
        evidence=_evidence(),
    )
    assessment = _section(grounded, "assessment")
    assert assessment["provenance"] == "clinician_required"
    assert "migraine" not in assessment["text"].casefold()
