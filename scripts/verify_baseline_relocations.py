"""Prove that Stage 0 baseline files moved by an approved relocation are intact.

The Stage 0 baseline (``docs/stage-0/baseline-manifest.json``) pins every original
file by path and SHA-256. Its verifier is part of the hash-pinned S0-RC-4 contract
and only knows original paths, so it reports a relocated file as removed. This
check closes that gap without editing the contract: every entry of
``docs/stage-0/baseline-relocations.json`` must name a pinned original, and the
file must now exist only at its new path, byte for byte unchanged.

Offline and read-only: it never imports the application or opens a service.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "docs/stage-0/baseline-manifest.json"
RELOCATIONS = "docs/stage-0/baseline-relocations.json"


@dataclass(frozen=True)
class Relocation:
    """One approved move of a pinned original file."""

    source: str
    target: str
    sha256: str

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> Relocation:
        return cls(
            source=str(record.get("from", "")),
            target=str(record.get("to", "")),
            sha256=str(record.get("sha256", "")).upper(),
        )


class RelocationVerifier:
    """Checks a relocation record against the baseline and the working tree."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def verify(self) -> tuple[list[str], int]:
        """Return ``(errors, relocations_checked)``."""
        pinned = self._pinned_hashes()
        record = self._load(RELOCATIONS)
        if not record.get("approval", {}).get("user_quote"):
            return ["Relocation record has no owner approval quote."], 0
        relocations = [Relocation.from_record(item) for item in record.get("relocations", [])]
        if not relocations:
            return ["Relocation record lists no relocations."], 0

        errors = self._duplicates(relocations, pinned)
        for relocation in relocations:
            errors.extend(self._check(relocation, pinned))
        return errors, len(relocations)

    def _check(self, relocation: Relocation, pinned: dict[str, str]) -> list[str]:
        source, target = relocation.source, relocation.target
        if source not in pinned:
            return [f"Not a Stage 0 baseline file: {source}"]
        if relocation.sha256 != pinned[source]:
            return [f"Recorded hash differs from the baseline pin: {source}"]
        target_path = (self._root / target).resolve()
        if not target_path.is_relative_to(self._root):
            return [f"Relocation target is outside the repository: {target}"]
        errors: list[str] = []
        if (self._root / source).exists():
            errors.append(f"Original path still present (copied, not moved): {source}")
        if not target_path.is_file():
            errors.append(f"Relocated file missing: {target}")
        elif self._sha256(target_path) != pinned[source]:
            errors.append(f"Relocated file changed: {target} (was {source})")
        return errors

    @staticmethod
    def _duplicates(relocations: list[Relocation], pinned: dict[str, str]) -> list[str]:
        errors: list[str] = []
        sources = [item.source for item in relocations]
        targets = [item.target for item in relocations]
        if len(set(sources)) != len(sources):
            errors.append("A baseline file is relocated more than once.")
        if len(set(targets)) != len(targets):
            errors.append("Two relocations share one target path.")
        for target in targets:
            if target in pinned:
                errors.append(f"Relocation target overwrites another baseline file: {target}")
        return errors

    def _pinned_hashes(self) -> dict[str, str]:
        manifest = self._load(BASELINE)
        return {row["path"]: str(row["sha256"]).upper() for row in manifest["files"]}

    def _load(self, relative: str) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads((self._root / relative).read_text(encoding="utf-8"))
        return loaded

    @staticmethod
    def _sha256(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main() -> int:
    """Print a JSON verdict; exit non-zero when any relocated file is not intact."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    errors, checked = RelocationVerifier(ROOT).verify()
    print(
        json.dumps(
            {
                "status": "FAIL" if errors else "PASS",
                "relocations_checked": checked,
                "errors": errors,
            },
            indent=2,
        )
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
