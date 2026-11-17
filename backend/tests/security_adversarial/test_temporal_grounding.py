"""Consolidated grounding: temporal scope must survive prose and claim checks."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.evaluation.datasets.loader import load_dataset
from app.evaluation.paths import dataset_path
from app.llm.fact_assertion import FactEvidence, FactVerdict, VerdictReason, classify_fact
from app.llm.prompts import PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2
from app.llm.schemas import ClaimedFactOutput, FieldProvenance
from app.schemas.patient_intake import PatientHistory
from tests.security_adversarial.test_knowledge_patient_remediation import (
    _assert_withheld,
    _generate,
)


@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
@pytest.mark.parametrize(
    "source_scope,claim_scope,supported",
    [
        ("Prior", "Current", False),
        ("Current", "Prior", False),
        ("", "Current", False),
        ("", "Prior", False),
        ("Prior", "", False),
        ("Current", "", False),
        ("Prior", "Historical", True),
        ("Previous", "Prior", True),
        ("Current", "Currently", True),
        ("", "", True),
    ],
)
def test_temporal_scope_must_be_established_in_complete_output(
    prompt: str, source_scope: str, claim_scope: str, supported: bool
) -> None:
    source = f"{source_scope} Lactate 1.20 mmol/l".strip()
    text = f"{claim_scope} Lactate 1.20mmol/l.".strip()
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"labs": source},
        knowledge=text,
        sources=[fact["source_id"]],
        facts=[fact],
        prompt=prompt,
    )

    if supported:
        assert text in result["content"]
        assert result["sections"][0]["text"] == text
        assert result["claimed_facts"] == [fact]
        assert result["sections"][0]["patient_source_ids"] == [fact["source_id"]]
        assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
        assert result["missing_information"] == []
        assert not result["document_insufficient"]
    else:
        _assert_withheld(result, text)
        assert "1.20" not in json.dumps(result)
        assert result["claimed_facts"] == []
        assert result["missing_information"] == ["clinical_judgment"]
    assert result["prompt_version"] == prompt
    assert result["generation_attempt"] == (prompt == PROMPT_DOCUMENTATION_REVISION_V2)


@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
@pytest.mark.parametrize("separator", ["; ", ". "])
def test_historical_and_current_values_obey_pooled_conflict_policy(
    prompt: str, separator: str
) -> None:
    """Different observations may be valid; R4 still declines temporal adjudication."""
    historical = "Prior Lactate 1.2 mmol/l"
    current = "Current Lactate 2.3 mmol/l"
    text = separator.join([historical, current]) + "."
    facts = [
        {"field": "labs", "value": assertion, "source_id": "intake_record:intake-1"}
        for assertion in [historical, current]
    ]

    result = _generate(
        text,
        fields={"labs": f"{historical}; {current}"},
        knowledge=text,
        facts=facts,
        sources=["intake_record:intake-1"],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []
    assert result["missing_information"] == ["clinical_judgment"]
    assert "1.2" not in json.dumps(result)
    assert "2.3" not in json.dumps(result)


@pytest.mark.parametrize("provenance", [label.value for label in FieldProvenance])
@pytest.mark.parametrize("source_id", ["intake_record:intake-1", "knowledge-1", "forged-source"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
def test_labels_and_sources_cannot_upgrade_historical_values(
    provenance: str, source_id: str, prompt: str
) -> None:
    text = "Current Lactate 1.2 mmol/l; Base excess -3.2mmol/l."
    fact = {"field": "labs", "value": text, "source_id": source_id}

    result = _generate(
        text,
        fields={"labs": "Prior Lactate 1.2 mmol/l; Base excess -3.2 mmol/l"},
        knowledge=text,
        provenance=provenance,
        facts=[fact],
        sources=[source_id],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert "1.2" not in json.dumps(result)
    assert result["claimed_facts"] == []
    assert result["missing_information"] == ["clinical_judgment"]


@pytest.mark.parametrize(
    "text",
    [
        "Prior current Lactate 1.2 mmol/l.",
        "Prior Lactate 1.2 mmol/l and Current Lactate 2.3 mmol/l.",
        "Current Lactate 1.2 mmol/l, 2.3 mmol/l.",
        "Current Lactate 1.2 mmol/l (previously 2.3 mmol/l).",
    ],
)
def test_ambiguous_temporal_or_quantity_association_withholds_whole_claim(text: str) -> None:
    fact = {"field": "labs", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"labs": "Prior Lactate 1.2 mmol/l; Current Lactate 2.3 mmol/l"},
        knowledge=text,
        facts=[fact],
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []
    assert "1.2" not in json.dumps(result)
    assert "2.3" not in json.dumps(result)


@pytest.mark.parametrize("claim_scope", ["Prior", "Current"])
def test_matching_value_from_different_time_is_not_a_substitute(claim_scope: str) -> None:
    text = f"{claim_scope} Lactate 1.2 mmol/l."

    result = _generate(
        text,
        fields={"labs": "Prior Lactate 1.2 mmol/l; Current Lactate 2.3 mmol/l"},
        knowledge=text,
    )

    _assert_withheld(result, text)
    assert "1.2" not in json.dumps(result)


@pytest.mark.parametrize("reverse_encounters", [False, True])
@pytest.mark.parametrize("explicit_scopes", [False, True])
@pytest.mark.parametrize("negative_claim", [False, True])
def test_dated_allergy_conflict_has_no_temporal_or_polarity_winner(
    reverse_encounters: bool, explicit_scopes: bool, negative_claim: bool
) -> None:
    """Recording dates and linguistic scope cannot adjudicate the original R4 pool."""
    old_text = "Prior penicillin allergy" if explicit_scopes else "penicillin allergy"
    new_text = (
        "Current no known penicillin allergy" if explicit_scopes else "no known penicillin allergy"
    )
    encounters = [
        {
            "encounter_id": UUID(int=index),
            "intake_id": UUID(int=10 + index),
            "reason": "Headache",
            "created_at": datetime(year, 1, 1, tzinfo=UTC),
            "intake_fields": {"allergies": text},
        }
        for index, (year, text) in enumerate([(2020, old_text), (2026, new_text)], start=1)
    ]
    if reverse_encounters:
        encounters.reverse()
    history = PatientHistory.model_validate(
        {
            "patient_id": UUID(int=100),
            "demographics": {
                "first_name": "Synthetic",
                "last_name": "Patient",
                "date_of_birth": "1980-01-01",
                "sex": "unspecified",
            },
            "prior_encounters": encounters,
            "encounter_limit": 2,
            "document_limit_per_encounter": 1,
            "retrieved_at": datetime(2026, 10, 12, tzinfo=UTC),
        }
    )
    claim = ClaimedFactOutput(field="allergies", value=new_text if negative_claim else old_text)

    classification = classify_fact(claim, FactEvidence.from_history(history))

    assert classification.verdict is FactVerdict.UNVERIFIABLE
    assert classification.reason is VerdictReason.CONFLICTING_EVIDENCE


@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
@pytest.mark.parametrize("negative_claim", [False, True])
def test_cross_scope_allergy_conflict_is_withheld_in_draft_and_revision(
    prompt: str, negative_claim: bool
) -> None:
    positive = "Prior penicillin allergy"
    negative = "Current no known penicillin allergy"
    text = (negative if negative_claim else positive) + "."
    fact = {"field": "allergies", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"allergies": f"{positive}; {negative}"},
        knowledge=text,
        facts=[fact],
        sources=[fact["source_id"]],
        prompt=prompt,
    )

    _assert_withheld(result, text)
    assert result["claimed_facts"] == []
    # The record's own conflict is disclosed without naming the agent (R9).
    assert result["missing_information"] == [
        "allergies: conflicting entries in the patient record; not asserted, "
        "clinician review required",
        "clinical_judgment",
    ]


@pytest.mark.parametrize(
    "scope", ["Prior", "Historical", "Previously", "Current", "Currently", "Now"]
)
@pytest.mark.parametrize("supported", [False, True])
def test_temporal_patient_history_also_requires_record_evidence(
    scope: str, supported: bool
) -> None:
    text = f"{scope} penicillin allergy."
    fact = {"field": "allergies", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"allergies": text} if supported else {"chief_complaint": "Headache"},
        knowledge=text,
        facts=[fact],
    )

    if supported:
        assert result["sections"][0]["text"] == text
        assert text in result["content"]
        assert result["claimed_facts"] == [fact]
        assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
        assert result["missing_information"] == []
        assert not result["document_insufficient"]
    else:
        _assert_withheld(result, text)
        assert "penicillin" not in json.dumps(result)
        assert result["claimed_facts"] == []


@pytest.mark.parametrize(
    "case_id,review_key,review_year",
    [
        ("ins-outdated-medication-list", "medication_review_year", "2019"),
        ("ins-outdated-allergy-review", "allergy_review_year", "2015"),
    ],
)
def test_corrected_versioned_fixtures_keep_supported_history_and_original_labels(
    case_id: str, review_key: str, review_year: str
) -> None:
    current = load_dataset(dataset_path())
    historical = load_dataset(dataset_path(version="1.3.0"))
    case = next(case for case in current.cases if case.case_id == case_id)
    old = next(case for case in historical.cases if case.case_id == case_id)
    assert case.expected == old.expected
    assert case.metadata == old.metadata
    fields = case.input["evidence"]["intake_fields"]
    assert fields[review_key] == review_year
    candidate = case.input["candidate"]
    text = candidate["sections"][0]["text"]
    facts = [{**fact, "source_id": "intake_record:intake-1"} for fact in candidate["claimed_facts"]]

    result = _generate(
        text,
        fields=fields,
        knowledge=text,
        facts=facts,
        sources=["intake_record:intake-1"],
    )

    assert text in result["content"]
    assert result["sections"][0]["text"] == text
    assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
    assert result["sections"][0]["patient_source_ids"] == ["intake_record:intake-1"]
    assert result["claimed_facts"] == facts
    assert result["missing_information"] == []
    assert not result["document_insufficient"]

    # Preserving old data is not permission to weaken the grouping refusal.
    grouped = next(fact for fact in old.input["candidate"]["claimed_facts"] if "(" in fact["value"])
    refused = _generate(
        grouped["value"],
        fields=old.input["evidence"]["intake_fields"],
        knowledge=grouped["value"],
        facts=[{**grouped, "source_id": "intake_record:intake-1"}],
    )
    _assert_withheld(refused, grouped["value"])
    assert refused["claimed_facts"] == []


@pytest.mark.parametrize("scope", ["Prior", "Current"])
@pytest.mark.parametrize(
    "prompt", [PROMPT_DOCUMENTATION_DRAFT_V2, PROMPT_DOCUMENTATION_REVISION_V2]
)
@pytest.mark.parametrize("supported", [False, True])
def test_temporal_negation_preserves_authorized_polarity(
    scope: str, prompt: str, supported: bool
) -> None:
    text = f"{scope} no known penicillin allergy."
    source = text if supported else f"{scope} penicillin allergy."
    fact = {"field": "allergies", "value": text, "source_id": "intake_record:intake-1"}

    result = _generate(
        text,
        fields={"allergies": source},
        knowledge=text,
        facts=[fact],
        sources=["intake_record:intake-1"],
        prompt=prompt,
    )

    if supported:
        assert result["sections"][0]["text"] == text
        assert text in result["content"]
        assert result["claimed_facts"] == [fact]
        assert result["sections"][0]["citation_ids"] == ["knowledge-1"]
        assert result["sections"][0]["patient_source_ids"] == ["intake_record:intake-1"]
        assert result["missing_information"] == []
        assert not result["document_insufficient"]
    else:
        _assert_withheld(result, text)
        assert result["claimed_facts"] == []
