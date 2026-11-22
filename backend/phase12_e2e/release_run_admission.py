"""Validate trusted manual runs and restore cumulative state without namespace resets."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

from app.evaluation.paths import configuration_path
from phase12_e2e.release_authorization import (
    RELEASE_OWNER,
    RELEASE_REPOSITORY,
    verify_authorization,
)
from phase12_e2e.release_inputs import release_dataset_path
from phase12_e2e.release_operator import gh_json, git_head, verify_ordinary_ci

ROOT = Path(__file__).resolve().parents[2]
AUTHORIZATION = ROOT / "reports/ci/release-authorization.json"
PUBLIC_KEY = ROOT / "docs/stage-2/release-approval-public.pem"
WORKFLOW = ".github/workflows/collect-release-evidence.yml"
STATE_FILES = {
    "traffic.sqlite3",
    "traffic.sqlite3-journal",
    "budget.sqlite3",
    "budget.sqlite3-journal",
}


def current_approval() -> tuple[dict[str, object], dict[str, object]]:
    """Read only validated signed input; no provider key is needed for admission."""
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY") != RELEASE_REPOSITORY
        or os.environ.get("GITHUB_ACTOR") != RELEASE_OWNER
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REF") != "refs/heads/master"
    ):
        raise ValueError("Only the owner's protected-branch manual workflow is admitted")
    encoded = os.environ.get("RELEASE_AUTHORIZATION_B64", "")
    if len(encoded) > 65_536:
        raise ValueError("Authorization input exceeds its size budget")
    envelope = json.loads(base64.b64decode(encoded, validate=True))
    payload = verify_authorization(
        envelope,
        PUBLIC_KEY.read_bytes(),
        expected_head=git_head(),
        dataset_sha256=hashlib.sha256(
            release_dataset_path(envelope["payload"]).read_bytes()
        ).hexdigest(),
        configuration_sha256=hashlib.sha256(configuration_path().read_bytes()).hexdigest(),
    )
    if (
        payload["head_sha"] != os.environ.get("GITHUB_SHA")
        or payload["nonce"] != os.environ.get("RELEASE_APPROVAL_NONCE")
        or payload["account_fingerprint"] != os.environ.get("RELEASE_ACCOUNT_FINGERPRINT")
    ):
        raise ValueError("Manual dispatch differs from the signed release authorization")
    return envelope, payload


def state_directory(payload: dict[str, object]) -> Path:
    """Derive one stable scope, never an arbitrary caller-selected accounting namespace."""
    root = ROOT / "reports/ci/release-account-state"
    candidate = root / str(payload["account_fingerprint"])
    if candidate.is_symlink() or not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid account-state location")
    return candidate


def prepare() -> None:
    """Check all prior collections before initializing any test-account accounting."""
    envelope, payload = current_approval()
    verify_ordinary_ci(payload["ci_run_id"], str(payload["head_sha"]))
    history = gh_json(
        f"repos/{RELEASE_REPOSITORY}/actions/workflows/collect-release-evidence.yml/runs?per_page=100"
    )
    if history["total_count"] > 100:
        raise ValueError("Complete collection history is required; refusing a truncated history")
    current = os.environ["GITHUB_RUN_ID"]
    destination = state_directory(payload)
    if destination.exists():
        raise ValueError(
            "Collection state must come from verified history, not leftover runner files"
        )
    account = str(payload["account_fingerprint"])
    prior_executed = None
    for run in sorted(history["workflow_runs"], key=lambda entry: entry["id"], reverse=True):
        if str(run["id"]) == current:
            continue
        title = run.get("display_title", "")
        if str(payload["nonce"]) in title:
            raise ValueError("Release approval nonce has already been recorded")
        if account not in title:
            continue
        if (
            run["event"] != "workflow_dispatch"
            or run["actor"]["login"] != RELEASE_OWNER
            or run["path"] != WORKFLOW
            or run["status"] != "completed"
        ):
            raise ValueError("Previous account collection has untrusted or unfinished identity")
        jobs = gh_json(f"repos/{RELEASE_REPOSITORY}/actions/runs/{run['id']}/jobs?per_page=100")[
            "jobs"
        ]
        steps = [
            step
            for job in jobs
            for step in job["steps"]
            if step["name"] == "Collect actual guarded release evidence"
        ]
        if not steps or all(step.get("conclusion") == "skipped" for step in steps):
            continue
        prior_executed = run
        break
    if prior_executed is not None:
        artifact = "release-account-state-" + account
        subprocess.run(
            [
                "gh",
                "run",
                "download",
                str(prior_executed["id"]),
                "--repo",
                RELEASE_REPOSITORY,
                "--name",
                artifact,
                "--dir",
                str(destination),
            ],
            capture_output=True,
            check=True,
            timeout=90,
        )
        seal = json.loads((destination / "state-evidence.json").read_text(encoding="utf-8"))
        if (
            payload.get("amendment")
            and seal["authorization"]["payload"].get("amendment") is None
            and payload["amendment"]["previous_nonce"] != seal["authorization"]["payload"]["nonce"]
        ):
            raise ValueError("The amendment does not name the retained original approval")
        if (
            seal["account_fingerprint"] != account
            or seal["collector_head_sha"] != prior_executed["head_sha"]
        ):
            raise ValueError("Previous account-state identity does not match trusted history")
        created = datetime.fromisoformat(
            prior_executed["created_at"].replace("Z", "+00:00")
        ).timestamp()
        verify_authorization(
            seal["authorization"],
            PUBLIC_KEY.read_bytes(),
            expected_head=prior_executed["head_sha"],
            expected_account=account,
            now=created,
        )
        files = {path.name for path in destination.iterdir()}
        if bool("traffic.sqlite3" in files) != bool("budget.sqlite3" in files):
            raise ValueError("Previous account state is incomplete; do not reset either ledger")
        if files != set(seal["files"]) | {"state-evidence.json"} or not set(seal["files"]).issubset(
            STATE_FILES
        ):
            raise ValueError("Unexpected or missing previous account-state files")
        for name, digest in seal["files"].items():
            path = destination / name
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("Previous accounting-state checksum failed")
    AUTHORIZATION.parent.mkdir(parents=True, exist_ok=True)
    with AUTHORIZATION.open("x", encoding="utf-8") as stream:
        json.dump(envelope, stream)
    print(
        json.dumps(
            {
                "status": "PASS",
                "head_sha": payload["head_sha"],
                "restored_previous_account_state": prior_executed is not None,
            }
        )
    )


def seal_state() -> None:
    """Preserve even failed/uncertain accounting, without uploading any credential value."""
    envelope, payload = current_approval()
    directory = state_directory(payload)
    directory.mkdir(parents=True, exist_ok=True)
    files = {}
    for path in directory.iterdir():
        if path.name == "state-evidence.json":
            continue
        if path.is_symlink() or path.name not in STATE_FILES or not path.is_file():
            raise ValueError("Unexpected account-state file")
        content = path.read_bytes()
        for name in ("GROQ_RELEASE_API_KEY", "STAGE2_PROVIDER_ADMISSION_SECRET"):
            secret = os.environ.get(name, "")
            if secret and secret.encode() in content:
                raise ValueError("Credential material must never enter accounting artifacts")
        files[path.name] = hashlib.sha256(content).hexdigest()
    seal = {
        "account_fingerprint": payload["account_fingerprint"],
        "collector_head_sha": payload["head_sha"],
        "collector_run_id": os.environ["GITHUB_RUN_ID"],
        "authorization": envelope,
        "files": files,
    }
    (directory / "state-evidence.json").write_text(json.dumps(seal, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"status": "PASS", "accounting_files": len(files), "credential_values_uploaded": False}
        )
    )


def publication() -> None:
    """Validate already-sanitized bytes without rewriting a hash-bound release bundle."""
    _, payload = current_approval()
    folder = ROOT / "reports/ci/release"
    manifest = json.loads((folder / "release-evidence.json").read_text(encoding="utf-8"))
    if manifest["head_sha"] != payload["head_sha"] or manifest["approval"]["payload"] != payload:
        raise ValueError("Release publication identity is inconsistent")
    for path in folder.rglob("*"):
        if path.is_symlink() or "receipt" in path.name or path.suffix == ".env":
            raise ValueError("Private capability files cannot be published")
        if path.is_file() and path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
    for entry in manifest["gates"].values():
        path = (folder / entry["artifact"]).resolve(strict=True)
        if (
            not path.is_relative_to(folder.resolve())
            or hashlib.sha256(path.read_bytes()).hexdigest() != entry["artifact_sha256"]
        ):
            raise ValueError("Release publication checksum failed")
    print(
        json.dumps({"status": "PASS", "publication_boundary": "sanitized immutable release bundle"})
    )


def main() -> int:
    """Run one explicit admission/state/publication phase with fail-closed errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "seal-state", "publication"))
    args = parser.parse_args()
    try:
        {"prepare": prepare, "seal-state": seal_state, "publication": publication}[args.action]()
        return 0
    except Exception as error:
        print(
            json.dumps({"status": "FAIL", "phase": args.action, "error_type": type(error).__name__})
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
