"""Exercise evidence gates against failures that must block a release."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from ci_results import REQUIRED, validate
from engineering_gates import (
    validate_junit,
    validate_release,
    validate_release_artifacts,
)
from engineering_workspace import EngineeringWorkspace


class EngineeringEvidenceTests(unittest.TestCase):
    """Invalid or absent evidence never counts as successful verification."""

    def test_every_mandatory_ci_job_blocks_on_non_success_or_absence(self) -> None:
        success = {name: {"result": "success"} for name in REQUIRED}
        self.assertEqual(validate(success)["status"], "PASS")
        for name in REQUIRED:
            for outcome in ("failure", "cancelled", "skipped", None):
                damaged = dict(success, **{name: {"result": outcome}})
                self.assertEqual(validate(damaged)["status"], "FAIL")
            missing = dict(success)
            missing.pop(name)
            with self.assertRaises(ValueError):
                validate(missing)

    def test_test_report_rejects_empty_skipped_failed_and_error_cases(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            for attributes in (
                'tests="0"',
                'tests="1" failures="1"',
                'tests="1" errors="1"',
                'tests="1" skipped="1"',
            ):
                with self.subTest(attributes=attributes):
                    path.write_text(f"<testsuite {attributes}/>", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        validate_junit(path)

    def test_release_rejects_missing_or_other_commit_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "reports/ci"
            folder.mkdir(parents=True)
            path = folder / "evaluation.json"
            for evidence in ({}, {"head_sha": "b" * 40, "gates": {}}):
                path.write_text(json.dumps(evidence), encoding="utf-8")
                with self.assertRaises(ValueError):
                    validate_release(path, "a" * 40, workspace=EngineeringWorkspace(root))

    def test_successful_test_report_preserves_actual_count(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            cases = "".join(f'<testcase name="check-{index}"/>' for index in range(7))
            path.write_text(
                f'<testsuites><testsuite tests="7">{cases}</testsuite></testsuites>',
                encoding="utf-8",
            )
            self.assertEqual(validate_junit(path)["tests"], 7)

    def test_release_bundle_requires_unchanged_in_bundle_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "reports/ci/release"
            folder.mkdir(parents=True)
            artifact = folder / "actual.json"
            artifact.write_text('{"status":"PASS"}', encoding="utf-8")
            entry = {
                "status": "PASS",
                "artifact": "actual.json",
                "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            }
            evidence = {
                "head_sha": "a" * 40,
                "gates": {
                    name: dict(entry)
                    for name in (
                        "provider",
                        "rag",
                        "database",
                        "model_regression",
                        "performance_smoke",
                    )
                },
            }
            path = folder / "release.json"
            path.write_text(json.dumps(evidence), encoding="utf-8")
            workspace = EngineeringWorkspace(root)
            self.assertEqual(
                validate_release_artifacts(path, "a" * 40, workspace=workspace),
                evidence,
            )
            with self.assertRaisesRegex(ValueError, "Signed successful"):
                validate_release(path, "a" * 40, workspace=workspace)
            artifact.write_text('{"status":"FAIL"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "checksum"):
                validate_release(path, "a" * 40, workspace=workspace)
            artifact.write_text('{"status":"PASS"}', encoding="utf-8")
            outside = folder.parent / "outside.json"
            outside.write_text('{"status":"PASS"}', encoding="utf-8")
            evidence["gates"]["provider"]["artifact"] = "../outside.json"
            path.write_text(json.dumps(evidence), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inside"):
                validate_release(path, "a" * 40, workspace=workspace)

    def test_archival_not_run_requires_an_exact_explicit_policy(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "results.xml"
            path.write_text(
                '<testsuite tests="2" skipped="1"><testcase classname="archive" name="replay">'
                '<skipped/></testcase><testcase name="required"/></testsuite>',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                validate_junit(path)
            result = validate_junit(path, frozenset({"archive::replay"}))
            self.assertEqual(result["optional_archives_not_run"], 1)


if __name__ == "__main__":
    unittest.main()
