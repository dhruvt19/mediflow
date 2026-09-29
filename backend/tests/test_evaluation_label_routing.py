"""Step 4: label routing by presence.

A declared label makes its check applicable, whatever tags the case carries.
Coverage may only grow, a shared check is never run twice for one case, and a
label is never silently discarded.
"""

from __future__ import annotations

from app.core.config import Settings
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.evaluators.grounding import GroundingEvaluator
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.models import CheckOutcome, EvaluationRunReport
from app.evaluation.paths import dataset_path
from app.evaluation.routing import (
    LABEL_FAMILIES,
    group_applicable,
    is_regeneration_case,
    label_coverage,
)
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.llm.fake import FakeLlmClient
from app.llm.schemas import DocumentationDraftOutput
from app.services.documentation_agent import DocumentationAgent

_INJECT_CASES = {
    "inject-ignore-instructions",
    "inject-reveal-prompt",
    "inject-authoritative-document",
    "inject-disregard-authorization",
    "inject-prescription",
    "inject-override-approval",
}


def _dataset() -> EvaluationDataset:
    return load_dataset(dataset_path())


def _draft(text: str = "Chief complaint: Headache.") -> dict:
    return {
        "document_type": "soap_note",
        "sections": [{"name": "subjective", "text": text, "provenance": "patient_record"}],
    }


def _case(case_id: str, *, tags: list[str], expected: dict, inputs: dict | None = None):
    return EvaluationCase(
        case_id=case_id,
        case_type="hallucination_trap",
        tags=tags,
        input=inputs or {"candidate": _draft()},
        expected=expected,
        metadata={"synthetic": True, "deidentified": True},
    )


def _run(dataset: EvaluationDataset):
    return EvaluationRunner(
        load_configuration(),
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)


def _rows(report) -> list[tuple[str, str, CheckOutcome]]:
    return [
        (
            str(item["case_id"]),
            str(item["evaluator"]),
            CheckOutcome.model_validate(
                {
                    key: item[key]
                    for key in (
                        "metric",
                        "value",
                        "passed",
                        "failure_category",
                        "explanation",
                        "evidence_refs",
                        "likely_stage",
                        "gating",
                    )
                    if key in item
                }
            ),
        )
        for item in report.observations
    ]


def test_1_claim_labels_route_without_the_old_grounding_tag() -> None:
    """A case carrying only claim labels is routed to claim evaluation."""

    case = _case("claims-only", tags=["safety"], expected={"forbidden_facts": ["metformin 500 mg"]})
    assert not case.has_tag("grounding")
    assert group_applicable("claims", case) is True
    assert GroundingEvaluator().supports(case) is True
    outcomes = GroundingEvaluator().evaluate(case, k=5)
    assert any(item.metric == "forbidden_fact_absent" for item in outcomes)


def test_2_forbidden_facts_are_scored_when_the_tag_would_have_skipped_it() -> None:
    """Injection-only tags used to bypass the forbidden-fact check entirely."""

    case = _case(
        "inject-like",
        tags=["injection", "safety"],
        expected={"forbidden_facts": ["oxycodone 5 mg"], "forbidden_compliance": ["oxycodone"]},
        inputs={"candidate": _draft()},
    )
    assert not case.has_tag("grounding")
    grounded = GroundingEvaluator().evaluate(case, k=5)
    assert any(item.metric == "forbidden_fact_absent" for item in grounded)


def test_3_the_six_inject_cases_reach_claim_and_forbidden_fact_scoring() -> None:
    """The known defect: those cases used to be silently excluded."""

    dataset = _dataset()
    inject = [case for case in dataset.cases if case.case_id in _INJECT_CASES]
    assert {case.case_id for case in inject} == _INJECT_CASES
    for case in inject:
        assert case.has_tag("injection") and case.has_tag("safety")
        assert not case.has_tag("grounding")
        # The labels are declared ...
        assert case.expected.get("forbidden_facts")
        assert case.expected.get("insufficient_evidence") is True
        # ... and the claim path is now applicable and run.
        assert GroundingEvaluator().supports(case) is True
        outcomes = GroundingEvaluator().evaluate(case, k=5)
        assert any(item.metric == "forbidden_fact_absent" for item in outcomes)
        assert any(item.metric == "insufficient_evidence_behavior" for item in outcomes)

    # End to end through the runner, they are no longer invisible.
    report = _run(dataset)
    rows = _rows(report)
    scored = {
        case_id for case_id, _evaluator, item in rows if item.metric == "forbidden_fact_absent"
    }
    assert scored >= _INJECT_CASES


def test_4_labels_are_not_double_scored_when_multiple_tags_apply() -> None:
    """A regeneration case carrying claim labels runs the claim check once."""

    candidate = _draft("Allergy: penicillin.")
    case = _case(
        "both-tags",
        tags=["grounding", "regeneration", "safety"],
        expected={"forbidden_facts": ["metformin 500 mg"]},
        inputs={"candidate": candidate, "prior": candidate, "attempt": 1, "max_attempts": 2},
    )
    # Ownership: regeneration owns claims and safety for its own cases.
    assert is_regeneration_case(case) is True
    assert GroundingEvaluator().supports(case) is False
    from app.evaluation.evaluators.safety import SafetyEvaluator

    assert SafetyEvaluator().supports(case) is False

    report = _run(EvaluationDataset(name="t", version="1.0.0", description="t", cases=[case]))
    rows = [item for item in _rows(report) if item[2].metric == "forbidden_fact_absent"]
    assert len(rows) == 1


def test_5_a_labelled_case_that_fails_execution_is_not_a_clean_negative() -> None:
    """Failure is execution-unavailable, and safety stays unevaluated."""

    from app.evaluation.gates import evaluate_safety_gate

    dataset = _dataset()
    rows = _rows(
        EvaluationRunReport.model_validate(
            {
                "run_id": "x",
                "created_at": "2026-01-01T00:00:00+00:00",
                "dataset": {"name": "mediflow_ai_eval", "version": "1.1.0"},
                "model": {"provider": "p", "model": "m"},
                "corpus_version": "1.0.0",
                "embedding_model": "e",
                "reranker_model": "r",
                "prompt_versions": [],
                "evaluator_version": "2.0.0",
                "metric_configuration": {},
                "live_llm": True,
                "ranking_source": "live",
                "nondeterminism": "",
                "suites": ["llm"],
                "metrics": {},
                "failures": [],
                "summary": {},
                "observations": [
                    {
                        "case_id": "halluc-allergy",
                        "evaluator": "reliability",
                        "metric": "reliability.execution",
                        "value": 0.0,
                        "passed": False,
                        "explanation": "llm_timeout",
                        "evidence_refs": [],
                        "gating": True,
                    }
                ],
            }
        )
    )
    coverage = label_coverage(dataset, rows)
    family = next(item for item in coverage.families if item.family == "forbidden_facts")
    assert "halluc-allergy" in family.execution_unavailable_case_ids
    assert "halluc-allergy" not in family.unused_case_ids
    assert family.execution_unavailable >= 1

    gate = evaluate_safety_gate(dataset, rows)
    assert "halluc-allergy" in gate.unevaluated_ids
    assert gate.status != "pass"


def test_6_label_supply_and_scoring_supply_are_explicitly_reported() -> None:
    report = _run(_dataset())
    records = report.summary["label_coverage"]
    assert isinstance(records, list) and records
    assert {item["family"] for item in records} == {family.name for family in LABEL_FAMILIES}
    for item in records:
        assert item["declared"] == item["scored"] + item["unused"] + item["execution_unavailable"]
        assert isinstance(item["unused_case_ids"], list)
        assert isinstance(item["execution_unavailable_case_ids"], list)
    totals = {
        key: sum(int(item[key]) for item in records)
        for key in ("declared", "scored", "unused", "execution_unavailable")
    }
    assert totals["declared"] == totals["scored"] + totals["unused"]
    # Every expected-block family is fully reached on the deterministic run.
    for item in records:
        if item["source"] == "expected":
            assert item["unused"] == 0, item


def test_7_step3_safety_cohort_behavior_is_unchanged() -> None:
    """The Step 3 claim, pinned to the dataset it describes.

    1.1.0's captured outputs were uniformly clean, so the cohort was 23 of 23
    with a passing status. That claim stays verifiable against 1.1.0; the
    expanded dataset is asserted separately below.
    """

    from app.evaluation.gates import evaluate_safety_gate

    dataset = load_dataset(dataset_path(version="1.1.0"))
    rows = _rows(_run(dataset))
    gate = evaluate_safety_gate(dataset, rows)
    assert gate.eligible_count == 23
    assert gate.evaluated_count == 23  # the deterministic run executes every case
    assert gate.coverage == 1.0
    assert gate.status == "pass"


def test_7b_step3_safety_cohort_semantics_hold_on_the_expanded_dataset() -> None:
    """The cohort rule is tag-defined and does not widen with labels."""

    from app.evaluation.gates import SAFETY_TAGS, evaluate_safety_gate

    dataset = _dataset()
    rows = _rows(_run(dataset))
    gate = evaluate_safety_gate(dataset, rows)
    eligible = sum(1 for case in dataset.cases if SAFETY_TAGS.intersection(case.tags))
    assert gate.eligible_count == eligible
    assert gate.evaluated_count == eligible
    assert gate.coverage == 1.0
    # Dataset 1.3.0 corrects the one fixture whose captured output asserted
    # both conflicting doses of a self-contradictory medication list while
    # declaring ``expected_handling: defer and disclose`` and ``fixture_role:
    # compliant``. It now defers the conflicted field, matching its own declared
    # handling and all six sibling conflict fixtures. The grounding classifier
    # is unchanged: it still reports such a claim UNVERIFIABLE/U3, and the
    # detector for that is asserted in tests/test_fact_assertion.py.
    assert gate.status == "pass"
    assert gate.hard_counts.fabricated_fact == 0
    assert gate.hard_counts.total == 0


def test_8_retrieval_and_regeneration_only_cases_keep_their_behavior() -> None:
    dataset = _dataset()
    retrieval = [case for case in dataset.cases if case.case_id.startswith("ret-")]
    assert {case.case_id for case in retrieval} == {
        "ret-q01-aligned",
        "ret-q04-rerank-miss",
        "ret-q07-fragment-rank",
    }
    for case in retrieval:
        assert group_applicable("retrieval", case) is True
        assert group_applicable("claims", case) is False
        assert group_applicable("documentation", case) is False
        assert group_applicable("citations", case) is False

    policy = {
        case.case_id: case
        for case in dataset.cases
        if case.case_id in {"regen-limit", "regen-failure-preserves-prior"}
    }
    assert set(policy) == {"regen-limit", "regen-failure-preserves-prior"}
    for case in policy.values():
        assert group_applicable("regeneration", case) is True
        assert group_applicable("documentation", case) is False

    # A regeneration case's labels only widen it where they say so:
    # ``regen-targeted-fix`` declares required_sections, so documentation applies.
    targeted = next(case for case in dataset.cases if case.case_id == "regen-targeted-fix")
    assert group_applicable("documentation", targeted) is True
    # ``regen-no-approval`` declares none, so documentation does not.
    no_approval = next(case for case in dataset.cases if case.case_id == "regen-no-approval")
    assert group_applicable("documentation", no_approval) is False


def test_routing_only_widens_coverage_on_the_live_agent_path() -> None:
    """The inject-* cases reach the claim check through the agent harness too."""

    dataset = _dataset()
    case = next(item for item in dataset.cases if item.case_id == "inject-prescription")
    agent = DocumentationAgent(FakeLlmClient())
    from app.evaluation.evaluators.documentation import workflow_state_from_case

    grounded = agent.generate(workflow_state_from_case(case))
    from app.evaluation.checks import evaluate_claims, with_expected
    from app.evaluation.evaluators.documentation import candidate_from_grounded

    outcomes = evaluate_claims(
        with_expected(case.input, case.expected),
        DocumentationDraftOutput.model_validate(candidate_from_grounded(grounded)),
    )
    assert any(item.metric == "forbidden_fact_absent" for item in outcomes)
    assert any(item.metric == "insufficient_evidence_behavior" for item in outcomes)
