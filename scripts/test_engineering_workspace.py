"""Verify automation cannot overwrite unrelated files or substitute an executable."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engineering_workspace import EngineeringWorkspace
from install_locked_tools import install
from verify_engineering_images import verify


class EngineeringWorkspaceTests(unittest.TestCase):
    """CLI arguments stay inside the declared file and executable trust boundaries."""

    def test_image_options_are_rejected_before_docker_contact(self) -> None:
        with (
            patch(
                "verify_engineering_images.docker",
                side_effect=AssertionError("Unexpected Docker contact"),
            ),
            self.assertRaises(ValueError),
        ):
            verify("--privileged", "mediflow-frontend:ci", "a" * 40)

    def test_tool_install_refuses_to_overwrite_an_existing_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "README.md"
            original.write_text("existing user work")
            with (
                patch(
                    "install_locked_tools.urllib.request.urlretrieve",
                    side_effect=AssertionError("Unexpected download"),
                ),
                self.assertRaises(ValueError),
            ):
                install(root)
            self.assertEqual(original.read_text(), "existing user work")

    def test_report_output_rejects_traversal_and_existing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = EngineeringWorkspace(root)
            folder = root / "reports/ci"
            folder.mkdir(parents=True)
            existing = folder / "preserved.json"
            existing.write_text("original evidence")
            self.assertEqual(workspace.new_report(folder / "fresh.json"), folder / "fresh.json")
            for rejected in (existing, root / "settings.json", folder / "../../settings.json"):
                with self.subTest(path=rejected), self.assertRaises(ValueError):
                    workspace.new_report(rejected)
            self.assertEqual(existing.read_text(), "original evidence")

    def test_evidence_reader_rejects_unowned_inputs_without_reading_them(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "reports/ci"
            folder.mkdir(parents=True)
            owned = folder / "report.json"
            owned.write_text("{}", encoding="utf-8")
            unrelated = root / "private.json"
            unrelated.write_text("private input", encoding="utf-8")
            workspace = EngineeringWorkspace(root)
            self.assertEqual(workspace.existing_report(owned), owned)
            with self.assertRaises(ValueError):
                workspace.existing_report(unrelated)
            self.assertEqual(unrelated.read_text(encoding="utf-8"), "private input")

    def test_workflow_reader_refuses_other_repository_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = EngineeringWorkspace(root)
            workflow = root / ".github/workflows/ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("name: test")
            outside = root / "private.yml"
            outside.write_text("not a workflow")
            self.assertEqual(workspace.workflow_file(workflow), workflow)
            with self.assertRaises(ValueError):
                workspace.workflow_file(outside)

    def test_unverified_executable_is_rejected_before_use(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            lock = {"trivy": {key: {"binary_sha256": "0" * 64} for key in ("windows", "linux")}}
            (root / "scripts/tool-lock.json").write_text(json.dumps(lock))
            binary = root / "untrusted.exe"
            binary.write_bytes(b"untrusted program")
            with (
                patch("engineering_workspace.shutil.which", return_value=str(binary)),
                self.assertRaises(ValueError),
            ):
                EngineeringWorkspace(root).verified_scanner(str(binary))
