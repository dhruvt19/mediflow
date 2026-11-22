"""Audit the actual installed graph and reject incomplete third-party coverage."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from engineering_workspace import EngineeringWorkspace


def name(value: str) -> str:
    """Use the packaging specification's distribution-name normalization."""
    return re.sub(r"[-_.]+", "-", value).lower()


def audit_locked_local_build(
    key: str,
    version: str,
    provenance: Path,
    output: Path,
    *,
    workspace: EngineeringWorkspace | None = None,
) -> tuple[dict, dict]:
    """Audit a public release only after proving the exact official CPU wheel identity."""
    root = Path(__file__).resolve().parents[1]
    lock = json.loads((root / "backend/third-party-artifacts.json").read_text(encoding="utf-8"))[
        key
    ]
    if version != lock["installed_version"]:
        raise ValueError("Unreviewed local-build dependency version")
    boundary = workspace or EngineeringWorkspace()
    provenance = boundary.existing_report(provenance)
    output = boundary.new_report(output)
    installs = json.loads(provenance.read_text(encoding="utf-8"))["install"]
    matching = [entry for entry in installs if name(entry["metadata"]["name"]) == key]
    if len(matching) != 1:
        raise ValueError("Exact installed-wheel provenance is required")
    entry = matching[0]
    source = entry["download_info"]
    url = urlparse(source["url"])
    if (
        entry["metadata"]["version"] != version
        or source["archive_info"]["hashes"].get("sha256") != lock["sha256"]
        or url.scheme != "https"
        or url.hostname not in lock["hosts"]
        or unquote(url.path).split("/")[-1] != lock["filename"]
    ):
        raise ValueError(
            "Installed local-build artifact does not match the reviewed official wheel"
        )
    report_path = output.with_name(output.stem + "-" + key + "-public-advisories.json")
    with tempfile.TemporaryDirectory(prefix="mediflow-public-advisory-") as directory:
        requirement = Path(directory) / "public-release.txt"
        requirement.write_text(f"{key}=={lock['advisory_version']}\n", encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pip_audit",
                "--requirement",
                str(requirement),
                "--no-deps",
                "--disable-pip",
                "--strict",
                "--progress-spinner",
                "off",
                "--format",
                "json",
                "--output",
                str(report_path),
            ],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
    rows = json.loads(report_path.read_text(encoding="utf-8"))["dependencies"]
    if (
        result.returncode not in {0, 1}
        or len(rows) != 1
        or name(rows[0]["name"]) != key
        or rows[0].get("skip_reason")
        or rows[0].get("version") != lock["advisory_version"]
    ):
        raise ValueError("Public-release advisory coverage did not complete")
    return rows[0], {
        "package": key,
        "installed_version": version,
        "advisory_version": lock["advisory_version"],
        "artifact_sha256": lock["sha256"],
        "official_wheel_provenance_verified": True,
        "reason": lock["reason"],
    }


def main() -> int:
    """Only the first-party editable source is covered by source gates instead."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--artifact-provenance", type=Path)
    args = parser.parse_args()
    args.output = EngineeringWorkspace().new_report(args.output)
    site = sysconfig.get_path("purelib")
    installed = {}
    for distribution in importlib.metadata.distributions(path=[site]):
        key = name(distribution.metadata["Name"])
        if key in installed:
            raise ValueError("Duplicate installed distribution metadata")
        installed[key] = distribution.version
    args.output.parent.mkdir(parents=True, exist_ok=True)
    raw = args.output.with_suffix(".raw.json")
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "--path",
            site,
            "--skip-editable",
            "--progress-spinner",
            "off",
            "--format",
            "json",
            "--output",
            str(raw),
        ],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    args.output.with_suffix(".stderr.log").write_text(process.stderr, encoding="utf-8")
    report = json.loads(raw.read_text(encoding="utf-8"))
    observed = {name(row["name"]): row for row in report["dependencies"]}
    missing = sorted(set(installed) - set(observed))
    invalid = []
    vulnerable = []
    first_party = []
    mappings = []
    for key, version in installed.items():
        row = observed.get(key)
        if row is None:
            continue
        if row.get("skip_reason"):
            if key == "mediflow-backend" and "editable" in row["skip_reason"]:
                first_party.append(key)
            elif key == "torch" and args.artifact_provenance is not None:
                row, mapping = audit_locked_local_build(
                    key, version, args.artifact_provenance, args.output
                )
                mappings.append(mapping)
            else:
                invalid.append(key)
        elif row.get("version") != version:
            invalid.append(key)
        if row.get("vulns"):
            vulnerable.append(key)
    result = {
        "status": "PASS"
        if process.returncode == 0 and not (missing or invalid or vulnerable)
        else "FAIL",
        "installed_distributions": len(installed),
        "reported_distributions": len(observed),
        "missing": missing,
        "unscannable_or_mismatched": invalid,
        "vulnerable_packages": vulnerable,
        "first_party_editable_source_gated_separately": first_party,
        "verified_public_release_advisory_mappings": mappings,
        "installed_inventory": installed,
    }
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "installed_inventory"}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
