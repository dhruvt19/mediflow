"""Regression coverage for known failures and the deterministic baseline."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.evaluation.cli import main
from app.evaluation.configuration import load_configuration
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.errors import BaselineMismatchError
from app.evaluation.evaluators.ranking import CapturedRankingSource
from app.evaluation.paths import baseline_path, dataset_path, known_failures_path
from app.evaluation.regression import (
    compare_to_baseline,
    load_baseline,
    load_known_failures,
    verify_known_failures,
)
from app.evaluation.runner import (
    EvaluationRunner,
    evaluators_for_suite,
    manifest_from_settings,
)
from app.evaluation.taxonomy import FailureCategory


def test_known_failures_are_still_detected() -> None:
    known = load_known_failures(known_failures_path(version="1.1.0"))
    expected = {item.expected_failure for item in known.cases}
    assert expected == set(FailureCategory)
    misses = verify_known_failures(
        known,
        evaluators_for_suite("all", CapturedRankingSource()),
        k=5,
    )
    assert misses == []


def test_cli_evaluate_and_regression_exit_zero(tmp_path: Path) -> None:
    dataset = dataset_path()
    output = tmp_path / "runs"
    assert main(["evaluate", "all", "--dataset", str(dataset), "--output-dir", str(output)]) == 0
    assert main(["validate-dataset", "--dataset", str(dataset)]) == 0
    baseline = tmp_path / "baseline.json"
    assert main(["write-baseline", "--dataset", str(dataset), "--output", str(baseline)]) == 0
    assert (
        main(
            [
                "evaluate",
                "regression",
                "--dataset",
                str(dataset),
                "--baseline",
                str(baseline),
                "--output-dir",
                str(output),
            ]
        )
        == 0
    )


def test_checked_in_baseline_is_deliberately_incomparable_to_2_0_0() -> None:
    """Metric definitions changed meaning at 2.0.0.

    The 1.0.0 baseline must be refused rather than silently compared, and it is
    deliberately not regenerated here.
    """

    dataset = load_dataset(dataset_path())
    config = load_configuration()
    report = EvaluationRunner(
        config,
        evaluators_for_suite("all", CapturedRankingSource()),
        manifest_from_settings(Settings(), ranking_source="captured_fixture"),
        suites=["all"],
    ).run(dataset)
    assert report.evaluator_version == "2.0.0"
    with pytest.raises(BaselineMismatchError):
        compare_to_baseline(report, load_baseline(baseline_path(version="1.1.0")), config)


def test_cli_rejects_a_malformed_dataset(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text('{"name": "x"}', encoding="utf-8")
    assert main(["validate-dataset", "--dataset", str(path)]) == 2


def test_evaluation_package_does_not_call_mutation_services() -> None:
    root = Path(__file__).resolve().parents[1] / "app" / "evaluation"
    text = "\n".join(path.read_text(encoding="utf-8") for path in root.rglob("*.py"))
    assert "workflow_action_service" not in text
    assert "appointment_service" not in text
    assert "patient_task_service" not in text
    assert "communication_draft_service" not in text
    assert "llm_api_key" not in text
