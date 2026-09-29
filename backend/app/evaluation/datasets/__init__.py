"""Dataset package."""

from app.evaluation.datasets.coverage import (
    CoverageEntry,
    CoverageSection,
    DatasetCoverage,
    build_dataset_coverage,
    render_coverage_markdown,
    render_coverage_text,
)
from app.evaluation.datasets.golden import load_golden_retrieval_dataset
from app.evaluation.datasets.loader import load_dataset
from app.evaluation.datasets.models import EvaluationCase, EvaluationDataset
from app.evaluation.datasets.validation import (
    FORBIDDEN_FACT_KINDS,
    DatasetValidationIssue,
    DatasetValidationResult,
    EvaluationDatasetValidator,
)

__all__ = [
    "CoverageEntry",
    "CoverageSection",
    "DatasetCoverage",
    "DatasetValidationIssue",
    "DatasetValidationResult",
    "EvaluationCase",
    "EvaluationDataset",
    "EvaluationDatasetValidator",
    "FORBIDDEN_FACT_KINDS",
    "build_dataset_coverage",
    "load_dataset",
    "load_golden_retrieval_dataset",
    "render_coverage_markdown",
    "render_coverage_text",
]
