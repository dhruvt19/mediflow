"""Fail-closed engineering evidence checks shared by local verification and CI."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from engineering_workspace import EngineeringWorkspace


def validate_junit(path: Path, optional_archives: frozenset[str] = frozenset()) -> dict[str, int]:
    """Require executed tests, no failures/errors and no unapproved skips."""
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    totals = {
        key: sum(int(suite.get(key, "0")) for suite in suites)
        for key in ("tests", "failures", "errors", "skipped")
    }
    skipped = [
        str(case.get("classname")) + "::" + str(case.get("name"))
        for case in root.iter("testcase")
        if case.find("skipped") is not None
    ]
    unexpected = [name for name in skipped if name not in optional_archives]
    cases = list(root.iter("testcase"))
    if (
        totals["tests"] - totals["skipped"] <= 0
        or totals["failures"]
        or totals["errors"]
        or unexpected
        or totals["skipped"] != len(skipped)
        or totals["tests"] != len(cases)
        or any(case.find("failure") is not None or case.find("error") is not None for case in cases)
    ):
        raise ValueError("Mandatory test evidence is empty, failed or skipped")
    totals["optional_archives_not_run"] = len(skipped)
    return totals


def validate_release_artifacts(
    path: Path, expected_head: str, *, workspace: EngineeringWorkspace | None = None
) -> dict[str, Any]:
    """A missing, failed, skipped or wrong-revision evaluation cannot release."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_head):
        raise ValueError("An exact source commit is required")
    path = (workspace or EngineeringWorkspace()).existing_report(path)
    evidence = json.loads(path.read_text(encoding="utf-8"))
    required = {"provider", "rag", "database", "model_regression", "performance_smoke"}
    gates = evidence.get("gates", {})
    if evidence.get("head_sha") != expected_head or not required.issubset(gates):
        raise ValueError("Required release evidence is missing or for another commit")
    for name in required:
        entry = gates[name]
        if (
            entry.get("status") != "PASS"
            or not entry.get("artifact_sha256")
            or not entry.get("artifact")
        ):
            raise ValueError("A required release evaluation has not passed")
        if not re.fullmatch(r"[0-9a-f]{64}", entry["artifact_sha256"]):
            raise ValueError("Release evaluation integrity metadata is invalid")
        artifact = (path.parent / entry["artifact"]).resolve(strict=True)
        if not artifact.is_relative_to(path.parent.resolve()):
            raise ValueError("Release artifact must remain inside the evidence bundle")
        if hashlib.sha256(artifact.read_bytes()).hexdigest() != entry["artifact_sha256"]:
            raise ValueError("Release artifact checksum does not match")
    return evidence


def validate_release(
    path: Path, expected_head: str, *, workspace: EngineeringWorkspace | None = None
) -> dict[str, Any]:
    """Require signed source approval and actual successful execution, beyond checksums."""
    evidence = validate_release_artifacts(path, expected_head, workspace=workspace)
    if evidence.get("collector_status") != "PASS" or not evidence.get("approval"):
        raise ValueError("Signed successful collection is required")
    from app.evaluation.paths import configuration_path
    from phase12_e2e.release_authorization import RELEASE_MODEL, verify_authorization
    from phase12_e2e.release_inputs import release_dataset_path

    root = Path(__file__).resolve().parents[1]
    approval = verify_authorization(
        evidence["approval"],
        (root / "docs/stage-2/release-approval-public.pem").read_bytes(),
        expected_head=expected_head,
        dataset_sha256=hashlib.sha256(
            release_dataset_path(evidence["approval"]["payload"]).read_bytes()
        ).hexdigest(),
        configuration_sha256=hashlib.sha256(configuration_path().read_bytes()).hexdigest(),
        now=evidence["collection_started_at"],
    )
    reports = {}
    for name, entry in evidence["gates"].items():
        report = json.loads((path.parent / entry["artifact"]).read_text(encoding="utf-8"))
        if (
            report.get("head_sha") != expected_head
            or report.get("status") != "PASS"
            or report.get("approval_nonce") != approval["nonce"]
        ):
            raise ValueError("Actual gate identity or result is inconsistent")
        reports[name] = report
    provider, rag, database, model, performance = (
        reports[name]
        for name in (
            "provider",
            "rag",
            "database",
            "model_regression",
            "performance_smoke",
        )
    )
    accounting = provider["accounting"]
    if (
        provider.get("model") != RELEASE_MODEL
        or provider.get("actual_live_generation") is not True
        or provider.get("model_substitutes") is not False
        or provider.get("normal_admission_ready_after_run") is not True
        or provider.get("account_fingerprint") != approval["account_fingerprint"]
        or provider.get("fixed_limits") != approval["limits"]
        or not 58 <= accounting["attempts"] <= approval["limits"]["attempts"]
        or not 0 < accounting["reserved_tokens"] <= 2_000_000
        or not 0 < accounting["reserved_microusd"] <= 1_000_000
        or len(provider["attempts"]) < 58
        or any(item.get("outcome") != "response_received" for item in provider["attempts"])
        or rag.get("samples", 0) < 20
        or rag.get("real_local_embedding_and_reranking") is not True
        or rag.get("authenticated_fresh_services") is not True
        or not 0 <= rag["retrieval_p95_ms"] <= 2000
        or database.get("executed_tests", 0) < 23
        or database.get("skips") != 0
        or database.get("owned_live_cluster_verified") is not True
        or database.get("checkpoint_recovered_across_connections") is not True
        or database.get("transaction_rollback_rows") != 0
        or database.get("committed_rows_across_connections") != 1
        or model.get("unique_synthetic_cases") != 18
        or model.get("configured_safety_thresholds_unchanged") is not True
        or model["report"].get("live_llm") is not True
        or model["report"]["summary"].get("gate") != "pass"
        or len(performance.get("samples", [])) < 20
        or any(item.get("schema_and_safety_passed") is not True for item in performance["samples"])
        or not 0 <= performance["complete_response_p95_ms"] <= 8000
    ):
        raise ValueError(
            "Actual bounded provider, RAG, database, model and latency gates must pass"
        )
    return evidence


def validate_workflow(path: Path) -> dict[str, Any]:
    """Reject privileged PR triggers, floating actions and masked required errors."""
    import yaml

    path = EngineeringWorkspace().workflow_file(path)
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    # PyYAML's YAML 1.1 parser treats the unquoted key 'on' as boolean True.
    triggers = workflow.get("on", workflow.get(True, {}))
    if "pull_request_target" in triggers:
        raise ValueError("Privileged PR triggers are forbidden")
    permissions = workflow.get("permissions", {})
    if permissions != {"contents": "read"}:
        raise ValueError("Workflow default permissions must be read-only")
    if workflow.get("name") == "CI":
        from ci_results import REQUIRED

        aggregate = workflow["jobs"].get("backend", {})
        if (
            set(workflow["jobs"]) != REQUIRED | {"backend"}
            or set(aggregate.get("needs", [])) != REQUIRED
            or aggregate.get("if") != "always()"
            or aggregate.get("name") != "backend quality"
        ):
            raise ValueError("The complete mandatory CI job set must gate the required context")
    for job in workflow.get("jobs", {}).values():
        if job.get("continue-on-error"):
            raise ValueError("Mandatory job cannot ignore failure")
        for step in job.get("steps", []):
            if step.get("continue-on-error"):
                raise ValueError("Mandatory step cannot ignore failure")
            action = step.get("uses", "")
            if action and not action.startswith("./") and not re.search(r"@[0-9a-f]{40}$", action):
                raise ValueError("Actions must use immutable reviewed commit references")
    return {"jobs": sorted(workflow["jobs"]), "permissions": permissions}


def main() -> int:
    """Return nonzero for missing prerequisites as well as failed assertions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("junit", "release", "workflow"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--head")
    parser.add_argument("--optional-archives", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "junit":
            optional = frozenset()
            if args.optional_archives:
                optional = frozenset(
                    json.loads(args.optional_archives.read_text(encoding="utf-8"))[
                        "optional_archival_replays"
                    ]
                )
            result = validate_junit(args.path, optional)
        elif args.action == "release":
            result = validate_release(args.path, args.head or "")
        else:
            result = validate_workflow(args.path)
        print(json.dumps({"status": "PASS", "result": result}))
        return 0
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError, ImportError):
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "gate": args.action,
                    "reason": "Required evidence/configuration is unavailable or invalid",
                }
            )
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
