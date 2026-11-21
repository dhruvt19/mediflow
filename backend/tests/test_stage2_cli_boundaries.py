"""Reject unowned model outputs and tampered Docker capabilities before side effects."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from phase12_e2e.ephemeral_storage import EphemeralStorageConfig
from phase12_e2e.prepare_models import integrity_report_path, private_model_path


def test_model_outputs_require_new_owned_temporary_paths() -> None:
    with tempfile.TemporaryDirectory(prefix="mediflow-stage2-") as directory:
        root = Path(directory)
        assert private_model_path(root / "models") == (root / "models").resolve()
        existing = root / "existing.json"
        existing.write_text("preserved", encoding="utf-8")
        for candidate in (existing, root / "../../outside-models"):
            with pytest.raises(ValueError):
                private_model_path(candidate)
        assert existing.read_text(encoding="utf-8") == "preserved"


def test_integrity_receipt_refuses_arbitrary_files(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        integrity_report_path(tmp_path / "settings.json")


def test_tampered_container_receipt_cannot_become_docker_options(tmp_path: Path) -> None:
    receipt = tmp_path / "identity.json"
    receipt.write_text(
        json.dumps({"run_id": "a" * 16, "container_name": "--format=untrusted"}),
        encoding="utf-8",
    )
    config = object.__new__(EphemeralStorageConfig)
    object.__setattr__(config, "receipt_path", receipt)
    with (
        patch(
            "phase12_e2e.ephemeral_storage.subprocess.run",
            side_effect=AssertionError("Docker must not run for an invalid receipt"),
        ),
        pytest.raises(ValueError, match="owned container name"),
    ):
        config.verify_container()
