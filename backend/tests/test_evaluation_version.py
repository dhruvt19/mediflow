"""The frozen evaluation metric contract is at evaluator version 2.0.0."""

from __future__ import annotations

from app.evaluation.configuration import load_configuration
from app.evaluation.paths import configuration_path
from app.evaluation.version import EVALUATOR_VERSION


def test_evaluator_version_is_two_zero_zero() -> None:
    assert EVALUATOR_VERSION == "2.0.0"


def test_metric_configuration_is_pinned_to_the_evaluator_version() -> None:
    """A config written for another contract must not silently load."""

    config = load_configuration(configuration_path())
    assert config.evaluator_version == EVALUATOR_VERSION
    assert config.evaluator_version == "2.0.0"


def test_contract_document_is_present_and_versioned() -> None:
    from pathlib import Path

    document = Path(__file__).resolve().parents[2] / "docs" / "evaluation-metrics.md"
    assert document.is_file()
    text = document.read_text(encoding="utf-8")
    assert "2.0.0" in text
    assert "wall_clock_including_retries" in text
