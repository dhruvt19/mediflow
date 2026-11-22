"""Constrain engineering CLI file effects and require the reviewed scanner binary."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EngineeringWorkspace:
    """Keep automation inside its declared repository and owned evidence directories."""

    def __init__(self, root: Path = ROOT) -> None:
        self.root = root.resolve(strict=True)

    def workflow_file(self, candidate: Path) -> Path:
        """Only inspect this project's workflow definitions, including resolved links."""
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(self.root / ".github/workflows"):
            raise ValueError(
                "Workflow input must remain inside this repository's workflow directory"
            )
        if resolved.suffix not in {".yml", ".yaml"}:
            raise ValueError("Workflow input must be a YAML file")
        return resolved

    def new_report(self, candidate: Path) -> Path:
        """Refuse arbitrary file writes or silent replacement of existing evidence."""
        if candidate.is_symlink():
            raise ValueError("Evidence output must not be a symbolic link")
        resolved = candidate.resolve()
        roots = [self.root / "reports/ci", self.root / "audit/stage-2"]
        # Dockerfile.quality explicitly reserves this mount for its caller's evidence.
        if os.name != "nt" and self.root == Path("/workspace"):
            roots.append(Path("/evidence"))
        if not any(resolved.is_relative_to(root) for root in roots):
            raise ValueError("Output must remain inside an owned engineering evidence directory")
        if resolved.suffix != ".json" or resolved.exists():
            raise ValueError("Choose a new JSON evidence filename; existing files are retained")
        return resolved

    def existing_report(self, candidate: Path) -> Path:
        """Read only bounded JSON evidence, never arbitrary caller-selected files."""
        if candidate.is_symlink():
            raise ValueError("Evidence input must not be a symbolic link")
        resolved = candidate.resolve(strict=True)
        roots = [self.root / "reports/ci", self.root / "audit/stage-2"]
        if os.name != "nt" and self.root == Path("/workspace"):
            roots.append(Path("/evidence"))
        if not any(resolved.is_relative_to(root) for root in roots):
            raise ValueError("Input must remain inside an owned engineering evidence directory")
        if resolved.suffix != ".json" or not resolved.is_file():
            raise ValueError("Evidence input must be a JSON file")
        if resolved.stat().st_size > 20 * 1024**2:
            raise ValueError("Evidence input exceeds the 20 MiB read budget")
        return resolved

    def verified_scanner(self, candidate: str) -> str:
        """An LLM-supplied executable path cannot select an arbitrary program."""
        found = shutil.which(candidate)
        if found is None:
            raise ValueError("The reviewed scanner executable is unavailable")
        binary = Path(found).resolve(strict=True)
        platform = "windows" if os.name == "nt" else "linux"
        lock = json.loads((self.root / "scripts/tool-lock.json").read_text(encoding="utf-8"))
        expected = lock["trivy"][platform]["binary_sha256"]
        with binary.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError("Scanner executable does not match the reviewed official release")
        return str(binary)
