"""Run the audited database-free selection and acceptance guards, without local .env files.

The manifest preserves the earlier audited offline suite. Database authorization
and connected checkpoint cases belong to the guarded acceptance runner instead.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    manifest = json.loads((ROOT / "offline-tests.json").read_text())
    with tempfile.TemporaryDirectory(prefix="mediflow-offline-") as temporary:
        env = dict(os.environ)
        env.pop("PHASE12_EPHEMERAL_RECEIPT", None)
        env.update(
            {
                "APP_ENV": "test",
                "LLM_API_KEY": "",
                "LLM_LIVE_TESTS": "false",
                "EVALUATION_LIVE": "false",
                "TRAFFIC_CONTROLS_ENABLED": "false",
                "TRAFFIC_KEY_SECRET": "",
                "TRAFFIC_STORE_PATH": temporary + "/unused.sqlite3",
                "JWT_SECRET_KEY": "test-only-secret-key-do-not-use-in-production",
                # No service should ever exist at this explicit unused target.
                "DATABASE_URL": "postgresql+psycopg://offline:offline@127.0.0.1:9/offline",
                "TEST_DATABASE_URL": "postgresql+psycopg://offline:offline@127.0.0.1:9/offline",
                "PHASE12_EVIDENCE_DIR": temporary,
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "ELASTICSEARCH_USERNAME": "",
                "ELASTICSEARCH_PASSWORD": "",
                "ELASTICSEARCH_INGESTION_USERNAME": "",
                "ELASTICSEARCH_INGESTION_PASSWORD": "",
                "QDRANT_API_KEY": "",
                "QDRANT_INGESTION_API_KEY": "",
                "QDRANT_TEST_SIGNING_KEY": "",
                "RAG_SEPARATE_INGESTION_CREDENTIALS": "false",
            }
        )
        command = [
            sys.executable,
            "-m",
            "pytest",
            "--noconftest",
            "-p",
            "no:cacheprovider",
            "-p",
            "ci_offline_guard",
            "-q",
            "-ra",
            "--tb=short",
        ]
        deselect = [arg for name in manifest["deselect"] for arg in ("--deselect", name)]
        first = subprocess.run(
            command + manifest["files"] + deselect + sys.argv[1:], cwd=ROOT, env=env, check=False
        )
        # Execute this even when the first selection fails, keeping both failures visible.
        second = subprocess.run(
            command + ["-p", "phase12_e2e.fixtures", manifest["separate_guard_suite"]],
            cwd=ROOT,
            env=env,
            check=False,
        )
        return first.returncode or second.returncode


if __name__ == "__main__":
    sys.exit(main())
