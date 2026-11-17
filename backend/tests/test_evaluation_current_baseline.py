"""The shipped default fixture baseline must support the public regression CLI."""

from pathlib import Path

from app.evaluation.cli import main


def test_default_regression_uses_the_shipped_compatible_baseline(tmp_path: Path) -> None:
    """Exercise real dataset, metric contracts, known failures and default paths."""
    assert main(["evaluate", "regression", "--output-dir", str(tmp_path)]) == 0
