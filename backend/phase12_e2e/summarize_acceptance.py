"""Independently verify complete suite results and preservation artifacts."""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from phase12_e2e.storage import DatabaseSnapshot


def suite_result(root: Path, name: str) -> dict[str, object]:
    directory = root / f"accepted-{name}"
    if (root / f"accepted-{name}-exit.txt").read_text(encoding="utf-8-sig").strip() != "0":
        raise RuntimeError(f"{name}: suite did not exit successfully")
    selection = json.loads((directory / "selection.json").read_text())
    if (
        selection["suite"] != name
        or selection["match"] is not None
        or selection["isolated_acceptance"] is not True
        or selection["checkpoint_schema"] != "phase12_acceptance"
    ):
        raise RuntimeError(f"{name}: incomplete or unexpected suite selection")
    junit = directory / f"{name}.xml"
    cases = list(ET.parse(junit).iter("testcase"))
    if not cases or any(
        case.find("failure") is not None or case.find("error") is not None for case in cases
    ):
        raise RuntimeError(f"{name}: empty, failed or errored JUnit evidence")
    skipped = [
        {"test": case.attrib["name"], "reason": case.find("skipped").attrib.get("message", "")}
        for case in cases
        if case.find("skipped") is not None
    ]
    if any(item["test"] != "test_live_openai_compatible_knowledge_query" for item in skipped):
        raise RuntimeError(f"{name}: unexpected skipped acceptance check")
    invariant_path = directory / "database-invariants.json"
    invariants = json.loads(invariant_path.read_text())
    before, after = (DatabaseSnapshot(**invariants[key]) for key in ("before", "after"))
    if "functions" not in before.definitions:
        raise RuntimeError(f"{name}: function-body preservation evidence missing")
    before.assert_preserved(after)
    return {
        "passed": len(cases) - len(skipped),
        "failed": 0,
        "errors": 0,
        "skipped": skipped,
        "pre_existing_rows_preserved": sum(len(rows) for rows in before.rows.values()),
        "schema_categories_preserved": sorted(before.definitions),
        "junit_sha256": hashlib.sha256(junit.read_bytes()).hexdigest(),
        "invariants_sha256": hashlib.sha256(invariant_path.read_bytes()).hexdigest(),
        "selection": selection,
    }


def main() -> None:
    root = Path(__file__).resolve().parents[2] / "audit/2026-11-02/acceptance"
    suites = {
        name: suite_result(root, name)
        for name in ("connected", "security", "regression", "lifecycle")
    }
    initial_report = json.loads((root / "accepted-connected/database-invariants.json").read_text())
    initial = DatabaseSnapshot(**initial_report["before"])
    for name in suites:
        report = json.loads((root / f"accepted-{name}/database-invariants.json").read_text())
        for phase in ("before", "after"):
            initial.assert_preserved(DatabaseSnapshot(**report[phase]))
    result = {
        "status": "passed",
        "database": "127.0.0.1:5560/mediflow_acceptance",
        "checkpoint_schema": "phase12_acceptance",
        "initial_rows_preserved_across_every_suite": sum(
            len(rows) for rows in initial.rows.values()
        ),
        "suites": suites,
        "provider_scope": "Fake completion clients; external provider acceptance excluded",
        "historical_database_acceptance": "Not claimed; damaged port-5543 storage remains separate",
    }
    output = root / "acceptance-summary.json"
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                name: {"passed": data["passed"], "skipped": len(data["skipped"])}
                for name, data in suites.items()
            }
        )
    )


if __name__ == "__main__":
    main()
