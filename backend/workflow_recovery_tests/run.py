"""Create a fresh disposable PostgreSQL target and run only MF-04 fault tests."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from dotenv import set_key


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    private = Path.home() / ".codex" / "mediflow-mf04-faults-20261102"
    private.mkdir(exist_ok=True)
    container = "mediflow-mf04-faults-20261102"
    volume = "mediflow_mf04_faults_20261102"
    for kind, name in (("container", container), ("volume", volume)):
        if subprocess.run(["docker", kind, "inspect", name], capture_output=True).returncode == 0:
            raise RuntimeError("Fault-test destination already exists; refusing overwrite")
    image = json.loads(
        subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
    )[0]["Image"]
    password = secrets.token_hex(24)
    url = f"postgresql+psycopg://mf04:{password}@127.0.0.1:5558/mediflow_mf04_faults"
    env = dict(
        os.environ,
        POSTGRES_PASSWORD=password,
        DATABASE_URL=url,
        APP_ENV="test",
        JWT_SECRET_KEY=secrets.token_hex(32),
        LLM_API_KEY="",
        LLM_LIVE_TESTS="false",
    )
    # Do not edit .env, .env.test or an existing database/container.
    set_key(str(private / "test.env"), "DATABASE_URL", url)
    set_key(str(private / "test.env"), "JWT_SECRET_KEY", env["JWT_SECRET_KEY"])
    subprocess.run(
        ["docker", "volume", "create", "--label", "com.mediflow.purpose=mf04-fault-tests", volume],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--name",
            container,
            "--label",
            "com.mediflow.purpose=mf04-fault-tests",
            "-e",
            "POSTGRES_PASSWORD",
            "-e",
            "POSTGRES_USER=mf04",
            "-e",
            "POSTGRES_DB=mediflow_mf04_faults",
            "-p",
            "127.0.0.1:5558:5432",
            "--mount",
            f"type=volume,src={volume},dst=/var/lib/postgresql/data",
            image,
        ],
        env=env,
        check=True,
        capture_output=True,
    )
    for _ in range(30):
        try:
            with psycopg.connect(
                url.replace("postgresql+psycopg:", "postgresql:"), connect_timeout=1
            ):
                break
        except psycopg.OperationalError:
            time.sleep(1)
    else:
        raise RuntimeError("Fault-test database did not become ready")
    evidence = backend.parent / "audit/2026-11-02/evidence"
    with (evidence / "mf04-migration.log").open("w") as log:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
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
        ],
        env=env,
        cwd=backend,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
