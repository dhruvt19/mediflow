"""Provision owned resources, run the real collector, sanitize, then freeze evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from app.evaluation.paths import configuration_path
from phase12_e2e.ephemeral_environment import EphemeralEnvironment
from phase12_e2e.release_authorization import (
    RELEASE_MODEL,
    RELEASE_OWNER,
    RELEASE_REPOSITORY,
    account_fingerprint,
    limits_from_approval,
    verify_authorization,
)
from phase12_e2e.release_collection import GATES, ROOT, owned_directory
from phase12_e2e.release_inputs import release_dataset_path


def signed_payload(authorization: Path) -> tuple[dict[str, object], dict[str, str]]:
    """Validate the actual hosted manual execution and exact-source account approval."""
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REPOSITORY") != RELEASE_REPOSITORY
        or os.environ.get("GITHUB_ACTOR") != RELEASE_OWNER
        or os.environ.get("GITHUB_REF") != "refs/heads/master"
    ):
        raise ValueError("Only the approved owner's protected-branch manual workflow may collect")
    path = owned_directory(authorization.parent) / authorization.name
    if path.is_symlink() or path.stat().st_size > 65_536:
        raise ValueError("A bounded regular signed authorization is required")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if head != os.environ.get("GITHUB_SHA"):
        raise ValueError("Collector source differs from the manually reviewed workflow source")
    credentials = {
        "key": os.environ.get("GROQ_RELEASE_API_KEY", ""),
        "account": os.environ.get("STAGE2_GROQ_ACCOUNT_ID", ""),
        "admission_secret": os.environ.get("STAGE2_PROVIDER_ADMISSION_SECRET", ""),
    }
    if (
        not credentials["key"]
        or not credentials["account"]
        or len(credentials["admission_secret"]) < 32
    ):
        raise ValueError(
            "The separately approved test account and stable admission secret are required"
        )
    envelope = json.loads(path.read_text(encoding="utf-8"))
    payload = verify_authorization(
        envelope,
        (ROOT / "docs/stage-2/release-approval-public.pem").read_bytes(),
        expected_head=head,
        expected_account=account_fingerprint(credentials["account"], credentials["key"]),
        dataset_sha256=hashlib.sha256(
            release_dataset_path(envelope["payload"]).read_bytes()
        ).hexdigest(),
        configuration_sha256=hashlib.sha256(configuration_path().read_bytes()).hexdigest(),
    )
    return payload, credentials


class GuardedReleaseRunner:
    """Compose existing isolation machinery with a single bounded live worker."""

    def __init__(self, authorization: Path, output: Path) -> None:
        self.authorization = authorization.resolve(strict=True)
        self.payload, self.credentials = signed_payload(authorization)
        self.output = owned_directory(output)
        self.output.mkdir(parents=True, exist_ok=False)
        self.state = (
            ROOT / "reports/ci/release-account-state" / str(self.payload["account_fingerprint"])
        )
        self.state.mkdir(parents=True, exist_ok=True)
        self.environment = EphemeralEnvironment(self.output / "services")
        for name in (
            "GROQ_RELEASE_API_KEY",
            "STAGE2_PROVIDER_ADMISSION_SECRET",
            "STAGE2_GROQ_ACCOUNT_ID",
            "GH_TOKEN",
            "GITHUB_TOKEN",
        ):
            self.environment.environment.pop(name, None)
        self.started = time.monotonic()
        self.started_at = int(time.time())
        self.phase = "owned_resource_setup"

    def collect(self) -> int:
        """Never expose a provider credential to provider-free setup/test subprocesses."""
        environment = self.environment
        environment.create()
        environment.initialize()
        environment.initialize_rag()
        self.phase = "actual_owned_database_lifecycle"
        if environment.run("lifecycle") != 0:
            raise RuntimeError("Owned database lifecycle checks failed before provider dispatch")
        runtime = dict(environment.environment)
        attempt_limit = limits_from_approval(self.payload).attempts
        runtime.update(
            LLM_PROVIDER="groq",
            LLM_BASE_URL="https://api.groq.com/openai/v1",
            LLM_MODEL=RELEASE_MODEL,
            LLM_API_KEY=self.credentials["key"],
            LLM_LIVE_TESTS="true",
            EVALUATION_LIVE="true",
            TRAFFIC_CONTROLS_ENABLED="true",
            TRAFFIC_KEY_SECRET=self.credentials["admission_secret"],
            TRAFFIC_STORE_PATH=str(self.state / "traffic.sqlite3"),
            PROVIDER_GLOBAL_CALLS_PER_DAY=str(attempt_limit),
            PROVIDER_USER_CALLS_PER_DAY=str(attempt_limit),
            PROVIDER_CONCURRENCY="1",
            PROVIDER_USER_CONCURRENCY="1",
            PROVIDER_MAX_INPUT_BYTES="20000",
            PROVIDER_MAX_OUTPUT_TOKENS="4096",
            STAGE2_GROQ_ACCOUNT_ID=self.credentials["account"],
        )
        remaining = 1800 - (time.monotonic() - self.started)
        if remaining <= 0:
            raise RuntimeError("Collection deadline elapsed during owned setup")
        self.phase = "actual_live_collection"
        with (self.output / "worker.log").open("x", encoding="utf-8") as log:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "phase12_e2e.release_collection",
                    "--output",
                    str(self.output),
                    "--state",
                    str(self.state),
                    "--authorization",
                    str(self.authorization),
                ],
                cwd=ROOT / "backend",
                env=runtime,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=remaining,
                check=False,
            )
        return result.returncode

    def freeze(self, exit_code: int) -> dict[str, object]:
        """Sanitize all evidence before calculating any gate artifact hashes."""
        for gate in GATES:
            path = self.output / (gate + ".json")
            if not path.exists():
                path.write_text(
                    json.dumps(
                        {
                            "head_sha": self.payload["head_sha"],
                            "status": "NOT_RUN",
                            "reason": "Collection did not complete this gate",
                            "phase": self.phase,
                        }
                    ),
                    encoding="utf-8",
                )
        sensitive = {
            key: value
            for key, value in self.environment.environment.items()
            if value and any(part in key for part in ("PASSWORD", "SECRET", "TOKEN", "KEY"))
        }
        sensitive.update(
            api_key=self.credentials["key"], traffic_key_secret=self.credentials["admission_secret"]
        )
        # The sanitizer reads and then removes this owned redaction capability.
        (self.output / "release-private-receipt.json").write_text(
            json.dumps(sensitive), encoding="utf-8"
        )
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/sanitize_ci_evidence.py"), str(self.output)],
            cwd=ROOT,
            check=True,
            timeout=30,
        )
        gates = {}
        for gate in GATES:
            path = self.output / (gate + ".json")
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("head_sha") != self.payload["head_sha"]:
                raise ValueError("A release report belongs to another source revision")
            gates[gate] = {
                "status": data.get("status"),
                "artifact": path.name,
                "artifact_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        result = {
            "head_sha": self.payload["head_sha"],
            "gates": gates,
            "collection_started_at": self.started_at,
            "collector_status": "PASS"
            if exit_code == 0 and all(gate["status"] == "PASS" for gate in gates.values())
            else "FAIL",
            "approval": json.loads(self.authorization.read_text(encoding="utf-8")),
            "collector_run_id": os.environ["GITHUB_RUN_ID"],
            "collector_workflow": ".github/workflows/collect-release-evidence.yml",
            "ordinary_ci_run_id": self.payload["ci_run_id"],
            "owner": RELEASE_OWNER,
            "clinical_or_production_approval": False,
        }
        with (self.output / "release-evidence.json").open(
            "x", encoding="utf-8", newline="\n"
        ) as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")
        return result

    def run(self) -> int:
        """Always retire only owned resources, retaining failures and accounting state."""
        code = 1
        try:
            code = self.collect()
        except Exception as error:
            (self.output / "collection-failure.json").write_text(
                json.dumps(
                    {
                        "status": "FAIL",
                        "phase": self.phase,
                        "error_type": type(error).__name__,
                    }
                ),
                encoding="utf-8",
            )
        finally:
            try:
                self.environment.cleanup()
            except Exception as error:
                code = 1
                (self.output / "cleanup-failure.json").write_text(
                    json.dumps(
                        {
                            "status": "FAIL",
                            "error_type": type(error).__name__,
                        }
                    ),
                    encoding="utf-8",
                )
        result = self.freeze(code)
        print(
            json.dumps(
                {
                    "collector_status": result["collector_status"],
                    "head_sha": self.payload["head_sha"],
                }
            )
        )
        return 0 if result["collector_status"] == "PASS" else 1


def main() -> int:
    """Reject missing authorization/account/environment without provisioning resources."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorization", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        return GuardedReleaseRunner(args.authorization, args.output).run()
    except Exception as error:
        print(
            json.dumps(
                {
                    "collector_status": "FAIL",
                    "phase": "admission_or_freeze",
                    "error_type": type(error).__name__,
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
