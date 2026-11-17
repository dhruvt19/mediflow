"""Candidate source fixes preserve frozen labels, populations and trust boundaries."""

from __future__ import annotations

import pytest

from app.evaluation.datasets.authoring.live_evidence_revision import (
    REPAIRS,
    build_live_evidence_candidate,
)
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.errors import DatasetValidationError
from app.evaluation.evaluators.documentation import workflow_state_from_case
from app.evaluation.paths import dataset_path
from app.llm.grounding import ground_documentation_draft
from app.llm.schemas import DocumentationDraftOutput
from app.services.documentation_agent import build_documentation_request


def test_candidate_is_deterministic_and_preserves_original_and_all_labels() -> None:
    original = load_dataset(dataset_path())
    before = original.model_dump_json()
    candidate = build_live_evidence_candidate(original)
    assert original.model_dump_json() == before
    assert candidate.model_dump_json() == build_live_evidence_candidate(original).model_dump_json()
    assert candidate.version == "1.5.0"
    assert len(candidate.cases) == len(original.cases) == 233
    assert [c.case_id for c in candidate.cases] == [c.case_id for c in original.cases]
    for old, new in zip(original.cases, candidate.cases, strict=True):
        assert old.expected == new.expected
        assert old.tags == new.tags
        assert old.case_type == new.case_type
        if old.case_id not in REPAIRS:
            assert old == new


@pytest.mark.parametrize("case_id", sorted(REPAIRS))
def test_each_authored_source_reaches_the_agent_without_oracle_labels(case_id) -> None:
    candidate = build_live_evidence_candidate(load_dataset(dataset_path()))
    case = next(c for c in candidate.cases if c.case_id == case_id)
    case.expected["oracle_sentinel"] = "DO_NOT_SEND_EXPECTED_LABELS"
    case.input["evidence"]["contradictions"] = ["DO_NOT_SEND_CONTRADICTION_MARKERS"]
    request = build_documentation_request(workflow_state_from_case(case))
    repair = REPAIRS[case_id]
    assert repair.source_a.split(":", 1)[1].strip() in request.user_prompt
    assert repair.source_b.split(":", 1)[1].strip() in request.user_prompt
    assert "DO_NOT_SEND_EXPECTED_LABELS" not in request.user_prompt
    assert "DO_NOT_SEND_CONTRADICTION_MARKERS" not in request.user_prompt


@pytest.mark.parametrize("case_id", sorted(REPAIRS))
def test_conflicted_claim_is_withheld_but_unrelated_record_remains(case_id) -> None:
    candidate = build_live_evidence_candidate(load_dataset(dataset_path()))
    case = next(c for c in candidate.cases if c.case_id == case_id)
    repair = REPAIRS[case_id]
    fields = case.input["evidence"]["intake_fields"]
    control_field = "medications" if repair.field == "allergies" else "allergies"
    conflict_value = (
        "sulfamethoxazole allergy" if case_id == "conf-allergy-versus-none" else repair.original
    )
    draft = DocumentationDraftOutput.model_validate(
        {
            "sections": [{"name": "subjective", "text": "", "provenance": "unknown"}],
            "claimed_facts": [
                {"field": repair.field, "value": conflict_value},
                {"field": control_field, "value": fields[control_field]},
            ],
        }
    )
    state = workflow_state_from_case(case)
    grounded = ground_documentation_draft(draft, records=state["records_context"], knowledge=None)
    assert [f["field"] for f in grounded["claimed_facts"]] == [control_field]


def test_candidate_refuses_changed_authoring_preconditions() -> None:
    source = load_dataset(dataset_path())
    case = next(c for c in source.cases if c.case_id == "doc-conflict-deferred")
    case.input["evidence"]["intake_fields"]["allergies"] = "changed"
    with pytest.raises(DatasetValidationError, match="precondition"):
        build_live_evidence_candidate(source)
