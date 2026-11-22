"""Local owner-delegated signing tools; private key and provider key never enter reports."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from dotenv import dotenv_values

from app.evaluation.paths import configuration_path, dataset_path
from phase12_e2e.release_authorization import (
    PREVIOUS_APPROVAL_NONCE,
    RELEASE_MODEL,
    RELEASE_OWNER,
    RELEASE_REPOSITORY,
    SUPPLEMENTAL_CARRY,
    account_fingerprint,
    canonical_payload,
    limits_from_approval,
    verify_authorization,
)
from phase12_e2e.release_inputs import release_dataset_path
from phase12_e2e.release_limits import ReleaseLimits

ROOT = Path(__file__).resolve().parents[2]
PRIVATE_KEY = ROOT / "secrets/stage2-release-signing.pem"
PUBLIC_KEY = ROOT / "docs/stage-2/release-approval-public.pem"
BUDGET_AMENDMENT_APPROVAL = ROOT / "audit/stage-2/supplemental-owner-approval.json"
CI_JOBS = {
    "workflow and change policy",
    "frontend quality",
    "backend static and provider-free tests",
    "bounded negative gate verification",
    "fresh isolated acceptance",
    "production builds and artifact security",
    "backend quality",
}


def git_head() -> str:
    """Signing an uncommitted implementation is forbidden."""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode:
        raise ValueError("Commit and verify the complete source before authorizing collection")
    return head


def gh_json(endpoint: str) -> dict[str, object]:
    """Use the existing GitHub identity only with this fixed repository's API."""
    if not endpoint.startswith("repos/" + RELEASE_REPOSITORY + "/actions/"):
        raise ValueError("Only this repository's workflow evidence may be queried")
    result = subprocess.run(["gh", "api", endpoint], capture_output=True, check=True, timeout=30)
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise ValueError("Expected workflow evidence metadata")
    return value


def verify_ordinary_ci(run_id: int, head: str) -> None:
    """A successful aggregate alone cannot hide absent, skipped or failed prerequisites."""
    if run_id <= 0:
        raise ValueError("A positive ordinary CI run identifier is required")
    run = gh_json(f"repos/{RELEASE_REPOSITORY}/actions/runs/{run_id}")
    if (
        run.get("head_sha") != head
        or run.get("conclusion") != "success"
        or run.get("path") != ".github/workflows/ci.yml"
    ):
        raise ValueError("Successful exact-head ordinary CI is required")
    jobs = gh_json(f"repos/{RELEASE_REPOSITORY}/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    if {job["name"] for job in jobs} != CI_JOBS or any(
        job["conclusion"] != "success" for job in jobs
    ):
        raise ValueError("All seven actual ordinary CI jobs must pass")


def initialize_key() -> None:
    """Generate only the declared local private key; never replace an existing identity."""
    if PRIVATE_KEY.exists() or PUBLIC_KEY.exists():
        raise ValueError("Existing signing material is retained; do not regenerate identity")
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    descriptor = os.open(PRIVATE_KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(private)
    if os.name == "nt":
        owner = subprocess.check_output(["whoami"], text=True).strip()
        subprocess.run(
            [
                "icacls",
                str(PRIVATE_KEY),
                "/inheritance:r",
                "/grant:r",
                owner + ":(F)",
                "SYSTEM:(F)",
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    with PUBLIC_KEY.open("xb") as stream:
        stream.write(public)
    print(
        json.dumps(
            {
                "public_key_sha256": hashlib.sha256(public).hexdigest(),
                "private_key_published": False,
            }
        )
    )


def sign_release(
    run_id: int, decision: Path, output: Path, budget_amendment: Path | None = None
) -> None:
    """Bind actual delegated authority and tested source without inventing human review."""
    head = git_head()
    decision = decision.resolve(strict=True)
    destination = output.resolve()
    for path in (decision, destination):
        if not path.is_relative_to(ROOT / "audit/stage-2"):
            raise ValueError("Use the owned private Stage 2 execution-evidence directory")
    if output.is_symlink() or destination.exists() or decision.stat().st_size > 65_536:
        raise ValueError("Choose a fresh bounded authorization output")
    owner = json.loads(decision.read_text(encoding="utf-8"))
    if (
        owner.get("head_sha") != head
        or owner.get("ci_run_id") != run_id
        or owner.get("decision_type") != "owner-delegated-engineering-release"
        or not owner.get("actual_owner_response")
        or owner.get("independent_human_diff_review_claimed") is not False
    ):
        raise ValueError("An actual recorded owner delegation for this reviewed source is required")
    verify_ordinary_ci(run_id, head)
    credentials = dotenv_values(ROOT / "secrets/stage2-access.env")
    account = json.loads((ROOT / "secrets/stage2-test-account.json").read_text())
    key = credentials.get("GROQ_TEST_API_KEY") or ""
    account_id = credentials.get("GROQ_TEST_ACCOUNT_ID") or ""
    if (
        not key
        or not account_id
        or hashlib.sha256(key.encode()).hexdigest() != account["key_sha256"]
    ):
        raise ValueError("The separately approved test account credential changed")
    issued = int(time.time())
    payload = {
        "schema": 1,
        "owner": RELEASE_OWNER,
        "repository": RELEASE_REPOSITORY,
        "head_sha": head,
        "ci_run_id": run_id,
        "account_fingerprint": account_fingerprint(account_id, key),
        "dataset_sha256": hashlib.sha256(dataset_path().read_bytes()).hexdigest(),
        "configuration_sha256": hashlib.sha256(configuration_path().read_bytes()).hexdigest(),
        "owner_decision_sha256": hashlib.sha256(decision.read_bytes()).hexdigest(),
        "nonce": secrets.token_hex(16),
        "issued_at": issued,
        "expires_at": issued + 3600,
        "limits": asdict(ReleaseLimits(model=RELEASE_MODEL)),
    }
    if budget_amendment is not None:
        amended_path = BUDGET_AMENDMENT_APPROVAL
        if (
            budget_amendment.is_symlink()
            or budget_amendment.resolve(strict=True) != amended_path
            or amended_path.stat().st_size > 65_536
        ):
            raise ValueError("Use the bounded private actual amendment-approval receipt")
        amendment = json.loads(amended_path.read_text(encoding="utf-8"))
        plan = ROOT / "docs/stage-2/SUPPLEMENTAL_VERIFICATION_PLAN.md"
        if (
            not amendment.get("actual_owner_response")
            or amendment.get("decision") != "approve-supplemental-verification-plan"
            or amendment.get("plan_sha256") != hashlib.sha256(plan.read_bytes()).hexdigest()
            or amendment.get("carry_forward") != SUPPLEMENTAL_CARRY
            or amendment.get("cumulative_attempts") != 90
            or amendment.get("new_window_seconds") != 1800
            or amendment.get("cumulative_tokens") != 2_000_000
            or amendment.get("cumulative_microusd") != 1_000_000
            or amendment.get("dataset_version") != "1.5.0"
        ):
            raise ValueError("The actual owner's explicit supplemental-plan approval is required")
        payload["amendment"] = {
            "kind": "supplemental-window-cumulative-90",
            "owner_approval_sha256": hashlib.sha256(amended_path.read_bytes()).hexdigest(),
            "carry_forward": SUPPLEMENTAL_CARRY,
            "previous_nonce": PREVIOUS_APPROVAL_NONCE,
            "dataset_version": "1.5.0",
        }
        payload["limits"] = asdict(limits_from_approval(payload))
        payload["dataset_sha256"] = hashlib.sha256(
            release_dataset_path(payload).read_bytes()
        ).hexdigest()
        if amendment.get("candidate_sha256") != payload["dataset_sha256"]:
            raise ValueError("The approved engineering candidate fingerprint changed")
    private = serialization.load_pem_private_key(PRIVATE_KEY.read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise ValueError("The approved local Ed25519 identity is required")
    envelope = {
        "payload": payload,
        "signature": base64.b64encode(private.sign(canonical_payload(payload))).decode(),
    }
    verify_authorization(envelope, PUBLIC_KEY.read_bytes(), expected_head=head)
    with destination.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(envelope, stream, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "head_sha": head,
                "nonce": payload["nonce"],
                "authorization_file": str(destination),
                "credential_published": False,
            }
        )
    )


def main() -> int:
    """Prepare signing material or sign a fresh reviewed execution receipt."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("initialize-key")
    sign = commands.add_parser("sign")
    sign.add_argument("--ci-run-id", type=int, required=True)
    sign.add_argument("--owner-decision", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)
    sign.add_argument("--budget-amendment", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "initialize-key":
            initialize_key()
        else:
            sign_release(args.ci_run_id, args.owner_decision, args.output, args.budget_amendment)
        return 0
    except Exception as error:
        print(json.dumps({"status": "FAIL", "error_type": type(error).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
