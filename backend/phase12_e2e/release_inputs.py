"""Select only explicitly approved versioned engineering inputs, never oracle labels."""

from pathlib import Path

from app.evaluation.paths import dataset_path
from phase12_e2e.release_authorization import limits_from_approval


def release_dataset_path(payload: dict[str, object]) -> Path:
    """Keep frozen defaults unless the signed supplemental source revision is present."""
    limits_from_approval(payload)
    return dataset_path(version="1.5.0") if payload.get("amendment") else dataset_path()
