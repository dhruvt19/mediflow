"""Scan only Git-visible source, retaining redacted findings and a source fingerprint."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from engineering_workspace import EngineeringWorkspace

ROOT = Path(__file__).resolve().parents[1]


def committed_sources(revision: str) -> tuple[str, list[tuple[str, bytes]]]:
    """Read the exact commit tree, excluding unrelated untracked user work."""
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Source scanning requires an exact 40-character commit")
    exact = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    tree = subprocess.check_output(["git", "ls-tree", "-r", "-z", exact], cwd=ROOT)
    entries = []
    for record in tree.split(b"\0"):
        if not record:
            continue
        metadata, relative = record.split(b"\t", 1)
        _mode, kind, oid = metadata.split()
        if kind != b"blob":
            raise ValueError("Source scanning requires explicit coverage for submodules")
        entries.append((relative.decode(), oid))
    raw = subprocess.check_output(
        ["git", "cat-file", "--batch"],
        cwd=ROOT,
        input=b"\n".join(oid for _, oid in entries) + b"\n",
    )
    offset = 0
    sources = []
    for relative, _oid in entries:
        end = raw.index(b"\n", offset)
        _hash, kind, size = raw[offset:end].split()
        if kind != b"blob":
            raise ValueError("Incomplete committed source evidence")
        offset = end + 1
        length = int(size)
        if len(raw[offset : offset + length]) != length:
            raise ValueError("Committed source data is truncated")
        sources.append((relative, raw[offset : offset + length]))
        offset += length + 1
    return exact, sources


def scan(scanner: str, output: Path, revision: str | None = None) -> int:
    """Never scan or package ignored real environment files, dumps or private audits."""
    workspace = EngineeringWorkspace()
    output = workspace.new_report(output)
    scanner = workspace.verified_scanner(scanner)
    visible = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    exact = None
    committed = None
    if revision is not None:
        exact, committed = committed_sources(revision)
    fingerprint = hashlib.sha256()
    count = 0
    with tempfile.TemporaryDirectory(prefix="mediflow-secret-scan-") as directory:
        temporary = Path(directory)
        source = temporary / "source"
        source.mkdir()
        selected = (
            committed
            if committed is not None
            else [(relative, None) for relative in sorted(set(visible) - {""})]
        )
        for relative, data in selected:
            if Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise ValueError("Source scan refuses paths outside its owned source tree")
            if data is None:
                path = ROOT / relative
                if not path.is_file():
                    continue
                if not path.resolve().is_relative_to(ROOT):
                    raise ValueError("Source scan refuses external symlink targets")
                data = path.read_bytes()
            fingerprint.update(relative.encode() + b"\0" + hashlib.sha256(data).digest())
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            count += 1
        if not count:
            raise ValueError("Source scan cannot pass with an empty source selection")
        raw = temporary / "scan.json"
        ignore = temporary / "empty-ignore"
        ignore.write_text("", encoding="utf-8")
        process = subprocess.run(
            [
                scanner,
                "fs",
                "--scanners",
                "secret",
                "--ignorefile",
                str(ignore),
                "--format",
                "json",
                "--output",
                str(raw),
                str(source),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        if process.returncode or not raw.is_file():
            raise RuntimeError("Mandatory source secret scanner did not complete")
        report = json.loads(raw.read_text(encoding="utf-8"))
        if report.get("SchemaVersion") != 2:
            raise ValueError("Unsupported secret scanner evidence")
        findings = []
        for result in report.get("Results", []):
            for secret in result.get("Secrets", []):
                findings.append(
                    {
                        "path": result["Target"],
                        "rule": secret["RuleID"],
                        "severity": secret["Severity"],
                        "line": secret["StartLine"],
                        "match_sha256": hashlib.sha256(
                            secret.get("Match", "").encode()
                        ).hexdigest(),
                    }
                )
        outcome = {
            "status": "FAIL" if findings else "PASS",
            "git_visible_files": count,
            "source_sha256": fingerprint.hexdigest(),
            "source_commit": exact,
            "findings": findings,
            "secret_values_published": False,
            "ignored_private_paths_scanned": False,
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(outcome, indent=2), encoding="utf-8")
        print(json.dumps({key: value for key, value in outcome.items() if key != "findings"}))
        return 1 if findings else 0


def main() -> int:
    """Propagate scanner errors as failures, not empty green reports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trivy", default="trivy")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision")
    args = parser.parse_args()
    return scan(args.trivy, args.output, args.revision)


if __name__ == "__main__":
    sys.exit(main())
