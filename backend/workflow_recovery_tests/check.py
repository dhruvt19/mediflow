"""Re-run MF-04 fault checks on the labelled, disposable target without resetting it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    values = dotenv_values(Path.home() / ".codex/mediflow-mf04-faults-20261102/test.env")
    target = make_url(values["DATABASE_URL"])
    if (target.host, target.port, target.database) != ("127.0.0.1", 5558, "mediflow_mf04_faults"):
        raise RuntimeError("Refusing a non-disposable test target")
    info = json.loads(
        subprocess.check_output(["docker", "inspect", "mediflow-mf04-faults-20261102"], text=True)
    )[0]
    if info["Config"]["Labels"].get("com.mediflow.purpose") != "mf04-fault-tests":
        raise RuntimeError("Fault-test container label mismatch")
    env = dict(os.environ, **values, APP_ENV="test", LLM_API_KEY="", LLM_LIVE_TESTS="false")
    evidence = backend.parent / "audit/2026-11-02/evidence"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--noconftest",
            "-p",
            "no:cacheprovider",
            "-q",
            "workflow_recovery_tests/test_atomic_workflows.py",
            f"--junitxml={evidence / 'mf04-postgres.xml'}",
            *sys.argv[1:],
        ],
        env=env,
        cwd=backend,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
