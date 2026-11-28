"""Offline tests for the Stage 0 baseline relocation check (AUD-035)."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import verify_baseline_relocations as relocations

ORIGINAL = b"Synthetic historical report fixture.\n"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


class RelocationFixture:
    """A throwaway repository with one pinned file moved into docs/history/."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "docs/stage-0").mkdir(parents=True)
        (root / "docs/history/reports").mkdir(parents=True)
        self.target = root / "docs/history/reports/OLD_REPORT.md"
        self.target.write_bytes(ORIGINAL)
        self.write_baseline([{"path": "OLD_REPORT.md", "sha256": _sha(ORIGINAL)}])
        self.write_record(
            [
                {
                    "from": "OLD_REPORT.md",
                    "to": "docs/history/reports/OLD_REPORT.md",
                    "sha256": _sha(ORIGINAL),
                }
            ]
        )

    def write_baseline(self, files: list[dict[str, str]]) -> None:
        path = self.root / relocations.BASELINE
        path.write_text(json.dumps({"files": files}), encoding="utf-8")

    def write_record(self, items: list[dict[str, str]], quote: str = "Yes, tidy it") -> None:
        record = {"approval": {"user_quote": quote}, "relocations": items}
        path = self.root / relocations.RELOCATIONS
        path.write_text(json.dumps(record), encoding="utf-8")

    def verify(self) -> list[str]:
        errors, _ = relocations.RelocationVerifier(self.root).verify()
        return errors


class BaselineRelocationTests(unittest.TestCase):
    """A moved original passes only while it is the same bytes at its new path."""

    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory(prefix="mediflow-relocation-")
        self.fixture = RelocationFixture(Path(self._directory.name))

    def tearDown(self) -> None:
        self._directory.cleanup()

    def test_an_unchanged_moved_file_passes(self) -> None:
        self.assertEqual(self.fixture.verify(), [])

    def test_an_edited_moved_file_fails(self) -> None:
        self.fixture.target.write_bytes(ORIGINAL + b"edited\n")
        self.assertTrue(any("changed" in error for error in self.fixture.verify()))

    def test_a_missing_moved_file_fails(self) -> None:
        self.fixture.target.unlink()
        self.assertTrue(any("missing" in error for error in self.fixture.verify()))

    def test_a_copy_left_at_the_original_path_fails(self) -> None:
        (self.fixture.root / "OLD_REPORT.md").write_bytes(ORIGINAL)
        self.assertTrue(any("still present" in error for error in self.fixture.verify()))

    def test_a_file_outside_the_baseline_cannot_be_relocated(self) -> None:
        self.fixture.write_record(
            [
                {
                    "from": "NEW.md",
                    "to": "docs/history/reports/NEW.md",
                    "sha256": _sha(ORIGINAL),
                }
            ]
        )
        self.assertTrue(any("Not a Stage 0" in error for error in self.fixture.verify()))

    def test_a_recorded_hash_must_match_the_baseline_pin(self) -> None:
        self.fixture.write_record(
            [
                {
                    "from": "OLD_REPORT.md",
                    "to": "docs/history/reports/OLD_REPORT.md",
                    "sha256": _sha(b"other"),
                }
            ]
        )
        self.assertTrue(any("baseline pin" in error for error in self.fixture.verify()))

    def test_duplicate_targets_and_overwrites_are_refused(self) -> None:
        self.fixture.write_baseline(
            [
                {"path": "OLD_REPORT.md", "sha256": _sha(ORIGINAL)},
                {"path": "KEEP.md", "sha256": _sha(b"keep")},
            ]
        )
        self.fixture.write_record(
            [
                {"from": "OLD_REPORT.md", "to": "KEEP.md", "sha256": _sha(ORIGINAL)},
                {"from": "OLD_REPORT.md", "to": "KEEP.md", "sha256": _sha(ORIGINAL)},
            ]
        )
        errors = self.fixture.verify()
        self.assertIn("A baseline file is relocated more than once.", errors)
        self.assertIn("Two relocations share one target path.", errors)
        self.assertTrue(any("overwrites another baseline file" in error for error in errors))

    def test_a_target_outside_the_repository_is_refused(self) -> None:
        self.fixture.write_record(
            [{"from": "OLD_REPORT.md", "to": "../outside.md", "sha256": _sha(ORIGINAL)}]
        )
        self.assertTrue(any("outside the repository" in error for error in self.fixture.verify()))

    def test_a_record_without_owner_approval_is_refused(self) -> None:
        self.fixture.write_record([], quote="")
        self.assertEqual(self.fixture.verify(), ["Relocation record has no owner approval quote."])

    def test_the_repository_record_passes(self) -> None:
        errors, checked = relocations.RelocationVerifier(relocations.ROOT).verify()
        self.assertEqual(errors, [])
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
