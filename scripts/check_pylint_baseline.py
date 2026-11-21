"""Fail on new Pylint diagnostics, higher complexity or any actual error/fatal."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from engineering_workspace import EngineeringWorkspace

ROOT = Path(__file__).resolve().parents[1]


def normalize(entry: dict[str, Any]) -> tuple[str, int | None]:
    """Ignore line movement, while retaining the function and numeric severity ceiling."""
    path = entry["path"].replace("\\", "/")
    if "/app/" in path:
        path = "app/" + path.split("/app/", 1)[1]
    elif path.startswith("backend/"):
        path = path.removeprefix("backend/")
    message = re.sub(r"\(line \d+\)", "(line *)", entry["message"])
    if entry["symbol"] == "cyclic-import":
        # Pylint attaches a whole-program cycle to whichever module it visits last.
        # The directed cycle itself, not that incidental attachment, is the debt.
        match = re.fullmatch(r"Cyclic import \((.+)\)", message)
        if match:
            nodes = match[1].split(" -> ")
            if len(nodes) > 1 and nodes[0] == nodes[-1]:
                nodes.pop()
            rotations = [nodes[index:] + nodes[:index] for index in range(len(nodes))]
            message = "Cyclic import (" + " -> ".join(min(rotations)) + ")"
            path = "<directed-import-cycle>"
    metric = re.search(r"\((\d+)/(\d+)\)", message)
    measured = int(metric[1]) if metric else None
    if metric:
        message = message[: metric.start()] + "(COUNT/" + metric[2] + ")" + message[metric.end() :]
    key = {
        "path": path,
        "symbol": entry["symbol"],
        "object": entry.get("obj", ""),
        "message": message,
    }
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest(), measured


def compare(current: list[dict[str, Any]], policy: dict[str, Any]) -> dict[str, Any]:
    """Existing technical debt is explicit; no score threshold can hide a new defect."""
    allowed = {row["fingerprint"]: row for row in policy["diagnostics"]}
    observed: Counter[str] = Counter()
    violations = []
    for entry in current:
        key, metric = normalize(entry)
        observed[key] += 1
        baseline = allowed.get(key)
        if (
            entry["type"] in {"error", "fatal"}
            or baseline is None
            or observed[key] > baseline["count"]
            or (metric is not None and metric > baseline["maximum_metric"])
        ):
            violations.append(entry)
    return {
        "status": "FAIL" if violations else "PASS",
        "diagnostics": len(current),
        "new_or_worsened": violations,
        "existing_debt_is_zero": not current,
    }


def main() -> int:
    """Execute the real installed analyzer and retain its original structured output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "backend/pylint-baseline.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = EngineeringWorkspace().new_report(args.output)
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "pylint",
            "app",
            "--rcfile=pyproject.toml",
            "--jobs=1",
            "--output-format=json",
        ],
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=1200,
        check=False,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.with_suffix(".raw.json").write_text(process.stdout, encoding="utf-8")
    args.output.with_suffix(".stderr.log").write_text(process.stderr, encoding="utf-8")
    if process.returncode & 33:
        raise RuntimeError("Pylint failed to analyze the selected source")
    current = json.loads(process.stdout)
    result = compare(current, json.loads(args.baseline.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "new_or_worsened"}))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
