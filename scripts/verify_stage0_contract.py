"""Validate Stage 0 traceability, evidence links and original source integrity.

This offline validator never imports the application or opens a service.
It validates documentation structure, not stakeholder approval or readiness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = (
    "RELEASE_SCOPE.md",
    "REQUIREMENTS_TRACEABILITY.md",
    "ARCHITECTURE_DECISIONS.md",
    "STAGE_0_VERIFICATION_REPORT.md",
    "docs/stage-0/BASELINE_AND_REPRODUCTION.md",
    "docs/stage-0/STATE_MACHINES.md",
    "docs/stage-0/ACCEPTANCE_BUDGETS.md",
    "docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md",
    "docs/stage-0/PRGD_EXTRACT.md",
    "docs/stage-0/APPROVAL_PACKET.md",
    "docs/stage-0/SCORING_CONTRACT.md",
    "docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md",
    "docs/stage-0/STAGE_0_CLOSEOUT.md",
)
TASK_IDS = {f"S00.{number:02d}" for number in range(1, 8)}
DECISION_IDS = {f"D{number:02d}" for number in range(1, 9)}
SIGNOFF_ROLES = {"Project Owner"}
CONTRACT_VERSION = "S0-RC-4"
NORMATIVE_PATHS = {
    "RELEASE_SCOPE.md",
    "REQUIREMENTS_TRACEABILITY.md",
    "ARCHITECTURE_DECISIONS.md",
    "docs/stage-0/baseline-manifest.json",
    "docs/stage-0/requirements.json",
    "docs/stage-0/route-inventory.json",
    "docs/stage-0/environment-names.json",
    "docs/stage-0/STATE_MACHINES.md",
    "docs/stage-0/OWNERSHIP_AND_BOUNDARIES.md",
    "docs/stage-0/ACCEPTANCE_BUDGETS.md",
    "docs/stage-0/APPROVAL_PACKET.md",
    "docs/stage-0/SCORING_CONTRACT.md",
    "docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md",
    "docs/stage-0/scoring-contract.json",
    "docs/stage-0/decision-register.json",
    "docs/stage-0/approval-evidence/engineering-plan-reviewed.md",
    "docs/stage-0/approval-evidence/project-owner-plan-approval.json",
    "docs/stage-0/SOLE_OWNER_APPROVAL.md",
    "docs/stage-0/approval-evidence/sole-owner-final-approval.json",
    "docs/stage-0/production-conditions.json",
    "STAGE_0_VERIFICATION_REPORT.md",
    "docs/stage-0/STAGE_0_CLOSEOUT.md",
    "scripts/verify_stage0_contract.py",
    "scripts/test_stage0_contract.py",
}
FIELDS = {
    "id",
    "requirement",
    "source",
    "implementation",
    "api_route",
    "service",
    "database_impact",
    "actor",
    "authorization",
    "test_coverage",
    "e2e_evidence",
    "status",
    "gap",
    "owner",
    "decision",
    "evidence",
}
EXPECTED = {
    *(f"FR-{number:03d}" for number in range(1, 9)),
    *(f"EXT-{number:03d}" for number in range(1, 13)),
    *(f"NFR-{number:03d}" for number in range(1, 18)),
}


def validate_scoring(scoring: dict[str, Any]) -> list[str]:
    """Prevent silent replacement or reweighting of the audit comparison model."""
    reference = json.loads(
        (ROOT / "reports/production-roadmap-2026-11-19/TASK_LEDGER.json").read_text()
    )
    expected_weights = [
        {"category": row["category"], "weight": row["weight"]} for row in reference["score_weights"]
    ]
    errors = []
    if scoring.get("weights") != expected_weights:
        errors.append("Original ten category names/order/weights changed.")
    if scoring.get("baseline_scores") != reference["baseline_scores"]:
        errors.append("Original I/E/P baseline scores changed.")
    if scoring.get("coverage_counts_are_score_denominators") is not False:
        errors.append("Release coverage inventories cannot replace weighted score denominators.")
    if scoring.get("new_scores_awarded") is not False:
        errors.append("Stage 0 documentation cannot award implementation/runtime score increases.")
    if scoring.get("contract_version") != CONTRACT_VERSION:
        errors.append("Scoring contract version mismatch.")
    return errors


def validate_manifest(manifest: dict[str, Any]) -> list[str]:
    """Reject normative document drift even if an old manifest is left in place."""
    errors: list[str] = []
    records = manifest.get("files", [])
    paths = [row.get("path") for row in records]
    if set(paths) != NORMATIVE_PATHS or len(paths) != len(set(paths)):
        errors.append("Contract manifest has missing, duplicate or unexpected normative files.")
    if manifest.get("contract_version") != CONTRACT_VERSION:
        errors.append("Contract manifest version mismatch.")
    for record in records:
        path = (ROOT / record["path"]).resolve()
        if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
            errors.append("Contract manifest references an unavailable/out-of-scope file.")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != record.get("sha256"):
            errors.append(f"Contract content differs from manifest: {record['path']}")
    return errors


def validate_gate(gate: dict[str, Any]) -> list[str]:
    """Check complete gate metadata, never authenticate a human signature."""
    blockers: list[str] = []
    if gate.get("contract_version") != CONTRACT_VERSION:
        blockers.append("Gate contract version mismatch.")
    if (
        gate.get("scope") != "FULL_STAGE_0_PERSONAL_PROJECT"
        or gate.get("approval_model") != "SOLE_OWNER"
    ):
        blockers.append("Full Stage 0 sole-owner scope/approval model missing.")
    if gate.get("production_status") != "BLOCKED" or gate.get("patient_data_use") != "BLOCKED":
        blockers.append("Stage 0 owner approval cannot assert production or clinical readiness.")
    if gate.get("stage0_status") != "PASS" or not gate.get("denominators_approved"):
        blockers.append("Stage 0 status or scoring contract lacks full required acceptance.")
    groups = (
        ("task_status", TASK_IDS, "PASS"),
        ("decisions", DECISION_IDS, "APPROVED"),
    )
    for name, expected_ids, expected_status in groups:
        values = gate.get(name)
        if not isinstance(values, dict) or set(values) != expected_ids:
            blockers.append(f"{name}: mandatory identifiers missing or unexpected.")
            continue
        for identifier, status in values.items():
            if status != expected_status:
                blockers.append(f"{identifier}: {status}")
    signoffs = gate.get("required_signoffs")
    if not isinstance(signoffs, dict) or set(signoffs) != SIGNOFF_ROLES:
        blockers.append("Required human sign-off roles missing or unexpected.")
        return blockers
    for role, approval in signoffs.items():
        if not isinstance(approval, dict) or approval.get("status") != "APPROVED":
            blockers.append(f"{role}: full required approval missing.")
            continue
        if not all(approval.get(field) for field in ("person", "signed_at", "evidence")):
            blockers.append(f"{role}: approval identity/date/evidence missing.")
            continue
        if approval.get("contract_version") != CONTRACT_VERSION:
            blockers.append(f"{role}: approval is not for the current contract.")
        if approval.get("scope") != "FULL_STAGE_0_PERSONAL_PROJECT":
            blockers.append(f"{role}: approval does not cover full personal-project Stage 0.")
        evidence_path = (ROOT / approval["evidence"]).resolve()
        if not evidence_path.is_relative_to(ROOT.resolve()) or not evidence_path.is_file():
            blockers.append(f"{role}: approval evidence is not a local retained artifact.")
        manifest_path = ROOT / "docs/stage-0/contract-manifest.json"
        if (
            not manifest_path.is_file()
            or approval.get("contract_manifest_sha256")
            != hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        ):
            blockers.append(f"{role}: approved contract manifest is missing or stale.")
    return blockers


def validate_owner_authority(receipt: dict[str, Any], conditions: dict[str, Any]) -> list[str]:
    """Check explicit final owner authority without inventing clinical qualifications."""
    errors: list[str] = []
    if (
        receipt.get("contract_version") != CONTRACT_VERSION
        or receipt.get("full_stage0_approved") is not True
    ):
        errors.append("Explicit final Stage 0 owner approval missing.")
    if receipt.get("approval_model") != "SOLE_OWNER" or not receipt.get("user_quote"):
        errors.append("Sole-owner approval evidence missing.")
    for key in (
        "clinical_qualification_asserted",
        "production_deployment_approved",
        "patient_data_use_approved",
    ):
        if receipt.get(key) is not False:
            errors.append("Owner project approval must not assert clinical/production authority.")
    if (
        conditions.get("production_status") != "BLOCKED"
        or conditions.get("patient_data_use") != "BLOCKED"
    ):
        errors.append("Production or patient-data conditions incorrectly passed.")
    rows = conditions.get("conditions", [])
    if {row.get("id") for row in rows} != {f"PC-{i:02}" for i in range(1, 9)} or len(rows) != 8:
        errors.append("Mandatory production conditions missing or duplicated.")
    if any(row.get("mandatory") is not True or row.get("status") != "PENDING" for row in rows):
        errors.append("Unverified production conditions cannot be waived or passed.")
    return errors


def validate_rows(rows: list[dict[str, Any]]) -> list[str]:
    """Check the candidate requirement inventory and mandatory row fields."""
    errors: list[str] = []
    identifiers = [row.get("id") for row in rows]
    if len(identifiers) != len(set(identifiers)) or set(identifiers) != EXPECTED:
        errors.append("Requirement identifiers are missing, duplicated or unexpected.")
    for row in rows:
        identifier = row.get("id", "unknown")
        if FIELDS - row.keys():
            errors.append(f"{identifier}: missing mandatory fields.")
        for field in FIELDS - {"test_coverage"}:
            if not row.get(field):
                errors.append(f"{identifier}: empty {field}.")
        if row.get("status") not in {"Verified", "Partial", "Missing", "Blocked"}:
            errors.append(f"{identifier}: unsupported status.")
        if row.get("status") == "Verified":
            errors.append(f"{identifier}: Verified requires a new approved evidence review.")
        for path in row.get("implementation", []) + row.get("test_coverage", []):
            if not (ROOT / path).exists():
                errors.append(f"{identifier}: missing source/test {path}.")
    return errors


def validate_contract() -> tuple[list[str], int]:
    """Validate contract artifacts and compare every preserved source hash."""
    errors: list[str] = []
    for relative in ARTIFACTS:
        path = ROOT / relative
        if not path.is_file():
            errors.append(f"Missing artifact: {relative}")
            continue
        content = path.read_text(encoding="utf-8-sig")
        if not content.startswith("# ") or content.count("```") % 2:
            errors.append(f"Invalid Markdown heading/fences: {relative}")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", content):
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                continue
            local = target.split("#", 1)[0]
            if local and not (path.parent / local).exists():
                errors.append(f"Broken link in {relative}: {target}")
    stage0 = ROOT / "docs/stage-0"
    errors.extend(validate_manifest(json.loads((stage0 / "contract-manifest.json").read_text())))
    errors.extend(validate_scoring(json.loads((stage0 / "scoring-contract.json").read_text())))
    errors.extend(
        validate_owner_authority(
            json.loads((stage0 / "approval-evidence/sole-owner-final-approval.json").read_text()),
            json.loads((stage0 / "production-conditions.json").read_text()),
        )
    )
    register = json.loads((stage0 / "decision-register.json").read_text())
    if {item["id"] for item in register["decisions"]} != DECISION_IDS or len(
        register["decisions"]
    ) != len(DECISION_IDS):
        errors.append("Current decision register is incomplete.")
    receipt = json.loads(
        (stage0 / "approval-evidence/project-owner-plan-approval.json").read_text()
    )
    reviewed = ROOT / receipt["reviewed_packet"]
    if hashlib.sha256(reviewed.read_bytes()).hexdigest() != receipt["reviewed_packet_sha256"]:
        errors.append("Owner-reviewed engineering packet content changed.")
    if any(
        receipt.get(key) is not False
        for key in (
            "clinical_approval",
            "production_deployment_approval",
            "patient_data_processing_approval",
            "cloud_spend_authorization",
        )
    ):
        errors.append(
            "Engineering plan approval must not be promoted to clinical/spend/deployment."
        )
    rows = json.loads((stage0 / "requirements.json").read_text(encoding="utf-8"))
    errors.extend(validate_rows(rows))
    markdown = (ROOT / "REQUIREMENTS_TRACEABILITY.md").read_text(encoding="utf-8")
    for identifier in EXPECTED:
        if f"## {identifier} —" not in markdown:
            errors.append(f"Missing rendered requirement: {identifier}")
    decisions = (ROOT / "ARCHITECTURE_DECISIONS.md").read_text(encoding="utf-8")
    for number in range(1, 7):
        if f"## ADR-S0-{number:03d}" not in decisions:
            errors.append(f"Missing ADR {number}.")
    manifest = json.loads((stage0 / "baseline-manifest.json").read_text(encoding="utf-8"))
    for record in manifest["files"]:
        path = ROOT / record["path"]
        if not path.is_file():
            errors.append(f"Original file removed: {record['path']}")
        elif hashlib.sha256(path.read_bytes()).hexdigest().upper() != record["sha256"]:
            errors.append(f"Original file changed: {record['path']}")
    return errors, len(manifest["files"])


def main() -> int:
    """Report a nonzero result for invalid contract or baseline mutation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true", help="Exercise negative row guards.")
    parser.add_argument(
        "--release-gate", action="store_true", help="Also refuse pending Stage 0 approvals."
    )
    args = parser.parse_args()
    try:
        errors, count = validate_contract()
        if args.self_check:
            rows = json.loads((ROOT / "docs/stage-0/requirements.json").read_text())
            if not validate_rows(rows[:-1]):
                errors.append("Negative self-check failed to reject missing requirement.")
            bad = [dict(row) for row in rows]
            bad[0]["status"] = "Verified"
            if not validate_rows(bad):
                errors.append("Negative self-check failed to reject unsupported verification.")
            if not validate_gate({"stage0_status": "PASS", "denominators_approved": True}):
                errors.append("Negative self-check failed to reject missing approval groups.")
            drifted = json.loads((ROOT / "docs/stage-0/scoring-contract.json").read_text())
            drifted["weights"][0]["weight"] += 1
            if not validate_scoring(drifted):
                errors.append("Negative self-check failed to reject changed original weights.")
        gate_blockers: list[str] = []
        if args.release_gate:
            gate = json.loads((ROOT / "docs/stage-0/release-gates.json").read_text())
            gate_blockers.extend(validate_gate(gate))
        print(
            json.dumps(
                {
                    "status": "FAIL" if errors else ("CONDITIONAL" if gate_blockers else "PASS"),
                    "errors": errors,
                    "original_files_checked": count,
                    "requirement_rows": len(EXPECTED),
                    "approval_validated": False,
                    "validation_scope": "Stage 0 artifact/baseline metadata only",
                    "overall_stage0_status": json.loads(
                        (ROOT / "docs/stage-0/release-gates.json").read_text()
                    )["stage0_status"],
                    "production_status": "BLOCKED",
                    "release_gate_blockers": gate_blockers,
                },
                indent=2,
            )
        )
        return int(bool(errors or gate_blockers))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"FAIL: contract validation could not complete ({type(exc).__name__}).")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
