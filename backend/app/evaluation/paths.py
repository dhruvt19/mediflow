"""Default locations for versioned evaluation artifacts."""

from __future__ import annotations

from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]

DATASET_NAME = "mediflow_ai_eval"
DATASET_VERSION = "1.4.0"

#: The separately versioned retrieval expansion fixture. It is never merged into
#: the Phase 5 golden retrieval dataset and is not the corpus evaluation set.
RETRIEVAL_EXPANSION_NAME = "mediflow_retrieval_expansion"
RETRIEVAL_EXPANSION_VERSION = "1.0.0"


def backend_root() -> Path:
    return _BACKEND_ROOT


def dataset_path(
    name: str = DATASET_NAME,
    version: str = DATASET_VERSION,
) -> Path:
    return _BACKEND_ROOT / "data" / "evaluation" / "datasets" / name / version / "dataset.json"


def retrieval_expansion_dataset_path() -> Path:
    return dataset_path(RETRIEVAL_EXPANSION_NAME, RETRIEVAL_EXPANSION_VERSION)


def configuration_path() -> Path:
    return _BACKEND_ROOT / "data" / "evaluation" / "config" / "default.json"


def baseline_path(
    name: str = DATASET_NAME,
    version: str = DATASET_VERSION,
) -> Path:
    return _BACKEND_ROOT / "data" / "evaluation" / "baselines" / f"{name}-{version}.json"


def known_failures_path(version: str = DATASET_VERSION) -> Path:
    return _BACKEND_ROOT / "data" / "evaluation" / "regression" / f"known_failures-{version}.json"


def golden_dataset_path() -> Path:
    return _BACKEND_ROOT / "data" / "knowledge" / "golden" / "dataset.json"
