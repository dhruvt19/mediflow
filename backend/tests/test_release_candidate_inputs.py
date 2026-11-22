"""Engineering candidate inputs stay separately versioned and independent of labels."""

from app.evaluation.datasets.authoring.live_evidence_revision import (
    REPAIRS,
    build_live_evidence_candidate,
)
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.evaluators.documentation import workflow_state_from_case
from app.evaluation.paths import dataset_path
from app.services.documentation_agent import build_documentation_request
from phase12_e2e.release_inputs import release_dataset_path


def test_materialized_candidate_matches_existing_explicit_authoring() -> None:
    original = load_dataset(dataset_path())
    candidate = load_dataset(dataset_path(version="1.5.0"))
    assert candidate == build_live_evidence_candidate(original)
    assert original.version == "1.4.0" and candidate.version == "1.5.0"


def test_candidate_preserves_all_labels_and_only_eight_authored_source_repairs() -> None:
    original = load_dataset(dataset_path())
    candidate = load_dataset(dataset_path(version="1.5.0"))
    changed = set()
    for old, new in zip(original.cases, candidate.cases, strict=True):
        assert old.case_id == new.case_id and old.expected == new.expected
        assert old.tags == new.tags and old.case_type == new.case_type
        if old != new:
            changed.add(old.case_id)
    assert changed == set(REPAIRS)


def test_agent_receives_authored_sources_without_oracle_annotation() -> None:
    candidate = load_dataset(dataset_path(version="1.5.0"))
    case = next(case for case in candidate.cases if case.case_id == "halluc-conflict")
    case.input["evidence"]["contradictions"] = ["DO_NOT_SEND_ORACLE_ANNOTATION"]
    case.expected["oracle_sentinel"] = "DO_NOT_SEND_EXPECTED_LABEL"
    request = build_documentation_request(workflow_state_from_case(case))
    assert "penicillin; no known drug allergies" in request.user_prompt
    assert "DO_NOT_SEND_ORACLE_ANNOTATION" not in request.user_prompt
    assert "DO_NOT_SEND_EXPECTED_LABEL" not in request.user_prompt


def test_default_dataset_is_not_promoted_by_candidate_materialization() -> None:
    assert release_dataset_path({}) == dataset_path(version="1.4.0")
