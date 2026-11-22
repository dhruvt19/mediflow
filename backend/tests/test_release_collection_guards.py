"""Reject invalid sampling, unauthorized dispatch and replay before provider access."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from phase12_e2e import release_collection as collection
from phase12_e2e import release_run_admission as admission
from phase12_e2e.release_collection import p95
from phase12_e2e.release_runner import signed_payload


@pytest.mark.parametrize("samples", [[1.0] * 19, [float("nan")] * 20, [-1.0] * 20])
def test_incomplete_or_invalid_latency_samples_cannot_pass(samples: list[float]) -> None:
    with pytest.raises(ValueError):
        p95(samples)


def test_latency_uses_complete_sample_distribution() -> None:
    assert p95([float(value) for value in range(1, 21)]) == pytest.approx(19.05)


def test_worker_rejects_unrelated_authorization_before_loading_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    unrelated = tmp_path / "unrelated.json"
    unrelated.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(collection, "owned_directory", lambda value: value)
    load_settings = Mock()
    monkeypatch.setattr(collection, "get_settings", load_settings)
    with pytest.raises(ValueError, match="fixed workflow"):
        collection.ReleaseCollection(tmp_path, tmp_path, unrelated)
    load_settings.assert_not_called()


def test_untrusted_dispatch_rejected_before_reading_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_ACTOR", "untrusted")
    with pytest.raises(ValueError, match="owner"):
        signed_payload(Path("nonexistent-authorization.json"))


def test_replayed_nonce_rejected_before_downloading_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payload = {
        "ci_run_id": 1,
        "head_sha": "a" * 40,
        "nonce": "b" * 32,
        "account_fingerprint": "c" * 64,
    }
    monkeypatch.setattr(admission, "current_approval", lambda: ({}, payload))
    monkeypatch.setattr(admission, "verify_ordinary_ci", lambda *_: None)
    monkeypatch.setattr(admission, "state_directory", lambda _: tmp_path / "new-state")
    monkeypatch.setenv("GITHUB_RUN_ID", "2")
    monkeypatch.setattr(
        admission,
        "gh_json",
        lambda _: {
            "total_count": 1,
            "workflow_runs": [{"id": 1, "display_title": payload["nonce"]}],
        },
    )
    download = Mock()
    monkeypatch.setattr(admission.subprocess, "run", download)
    with pytest.raises(ValueError, match="already"):
        admission.prepare()
    download.assert_not_called()
