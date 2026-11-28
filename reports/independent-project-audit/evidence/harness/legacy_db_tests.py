"""Audit harness: run DB-backed legacy backend tests that CI never executes.

Reuses the project's own receipt-bound EphemeralEnvironment to own ONE new
tmpfs PostgreSQL container on a random high loopback port, runs the legacy
tests/ conftest lifecycle (create_all/drop_all) against it, then removes only
that container. Never touches 5432/5543/5544/5545 or any shared service.

Usage (cwd = backend): .venv/Scripts/python <this file> EVIDENCE_DIR [pytest args...]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

BACKEND = Path.cwd().resolve()
sys.path.insert(0, str(BACKEND))

from phase12_e2e.ephemeral_environment import EphemeralEnvironment  # noqa: E402


def main() -> int:
    evidence = Path(sys.argv[1]).resolve()
    extra = sys.argv[2:]
    manifest = json.loads((BACKEND / "offline-tests.json").read_text())
    in_manifest = set(manifest["files"])
    files = sorted(
        p.relative_to(BACKEND).as_posix()
        for p in (BACKEND / "tests").rglob("test_*.py")
        if p.relative_to(BACKEND).as_posix() not in in_manifest
    )
    if "--only" in extra:
        cut = extra.index("--only")
        files, extra = extra[cut + 1 :], extra[:cut]
    (evidence).mkdir(parents=True, exist_ok=True)
    (evidence / "selected-files.json").write_text(json.dumps(files, indent=2))
    env = EphemeralEnvironment(evidence)
    try:
        env.create()
        env.phase = "legacy pytest"
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-q",
                "-ra",
                "--tb=short",
                f"--junitxml={evidence / 'legacy-db.xml'}",
                *extra,
                *files,
            ],
            cwd=BACKEND,
            env=env.environment,
            check=False,
            timeout=5400,
        )
        return result.returncode
    finally:
        env.cleanup()


if __name__ == "__main__":
    sys.exit(main())
