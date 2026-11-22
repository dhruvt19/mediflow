"""Enforce advisory decisions without hiding findings or treating a scan as remediation."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from engineering_workspace import EngineeringWorkspace


def findings(report: dict[str, Any]) -> list[dict[str, str]]:
    """Retain every Trivy severity, including unknown and vendor-unfixed issues."""
    if report.get("SchemaVersion") != 2 or not isinstance(report.get("Results"), list):
        raise ValueError("Complete scanner evidence is required")
    rows = []
    for target in report["Results"]:
        for entry in target.get("Vulnerabilities", []):
            rows.append(
                {
                    "id": entry["VulnerabilityID"],
                    "package": entry["PkgName"],
                    "installed": entry["InstalledVersion"],
                    "severity": entry["Severity"],
                    "fixed": entry.get("FixedVersion") or "",
                    "class": target["Class"],
                    "type": target["Type"],
                    "reference": entry.get("PrimaryURL") or "",
                }
            )
    return rows


def identity(entry: dict[str, str]) -> str:
    """Bind a decision to the exact advisory, ecosystem, package and installed version."""
    fields = ("id", "package", "installed", "severity", "fixed", "class", "type")
    return hashlib.sha256(
        json.dumps(
            {key: entry[key] for key in fields},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def decision_digest(entries: list[dict[str, Any]]) -> str:
    """Bind approval to every exact exception and its recorded rationale."""
    return hashlib.sha256(
        json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def evaluate(
    report: dict[str, Any], decisions: dict[str, Any], profile: str, scope: str
) -> dict[str, Any]:
    """Require real owner acceptance with expiry and an explicitly matching scope."""
    rows = findings(report)
    metadata = report.get("Metadata", {})
    target_types = {target.get("Type") for target in report["Results"]}
    expected_language = "python-pkg" if profile == "backend" else "node-pkg"
    if (
        report.get("ArtifactType") != "container_image"
        or not str(metadata.get("ImageID", "")).startswith("sha256:")
        or metadata.get("OS", {}).get("Family") != "debian"
        or not {"debian", expected_language}.issubset(target_types)
    ):
        raise ValueError("Complete actual runtime image and OS/language scan evidence is required")
    approval = decisions.get("approval")
    approved: set[str] = set()
    if (
        approval is not None
        and approval.get("actual_response")
        and approval.get("owner")
        and scope in approval.get("scopes", [])
        and date.fromisoformat(approval["expires"]) >= date.today()
        and approval.get("exceptions_sha256") == decision_digest(decisions.get("exceptions", []))
    ):
        approved = {
            entry["identity"]
            for entry in decisions.get("exceptions", [])
            if entry["profile"] == profile
            and entry.get("reason")
            and entry.get("owner")
            and entry.get("reassess_when")
        }
    unapproved = [entry for entry in rows if identity(entry) not in approved]
    return {
        "status": "FAIL" if unapproved else "PASS",
        "profile": profile,
        "scope": scope,
        "reported_findings": len(rows),
        "accepted_findings": len(rows) - len(unapproved),
        "unapproved_findings": unapproved,
        "ignored_severities": [],
        "production_security_certified": False,
    }


def main() -> int:
    """An absent report, approval or new finding cannot yield a green gate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--profile", choices=("backend", "frontend"), required=True)
    parser.add_argument("--scope", choices=("engineering", "production"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = EngineeringWorkspace().new_report(args.output)
    try:
        args.report = EngineeringWorkspace().existing_report(args.report)
        reviewed = (
            Path(__file__).resolve().parents[1] / "docs/stage-2/DEPENDENCY_RISK_ACCEPTANCE.json"
        )
        if args.decisions.resolve(strict=True) != reviewed.resolve(strict=True):
            raise ValueError("Only the reviewed repository decision ledger is accepted")
        result = evaluate(
            json.loads(args.report.read_text(encoding="utf-8")),
            json.loads(args.decisions.read_text(encoding="utf-8")),
            args.profile,
            args.scope,
        )
    except (OSError, ValueError, KeyError, TypeError):
        result = {
            "status": "FAIL",
            "reason": "Required scanner or decision evidence is invalid",
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "unapproved_findings"}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
