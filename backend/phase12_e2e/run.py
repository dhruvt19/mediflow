"""Run opt-in lifecycle or connected probes without the legacy conftest.

Usage (from backend): .venv/Scripts/python.exe -m phase12_e2e.run
Connected: .venv/Scripts/python.exe -m phase12_e2e.run --suite connected
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

from dotenv import dotenv_values

from phase12_e2e.acceptance_storage import PRIVATE, configured_storage


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-schema")
    parser.add_argument(
        "--suite", choices=("lifecycle", "connected", "security", "regression"), default="lifecycle"
    )
    parser.add_argument("--security-surface-only", action="store_true")
    parser.add_argument("--isolated-acceptance", action="store_true")
    parser.add_argument("--match", help="Focused pytest -k expression; omit for full acceptance")
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "mediflow-lifecycle-restoration-20261006",
    )
    args = parser.parse_args()
    args.checkpoint_schema = args.checkpoint_schema or (
        "phase12_acceptance" if args.isolated_acceptance else "phase12_contract_full"
    )
    backend = Path(__file__).resolve().parents[1]
    values = dotenv_values(
        PRIVATE / "test.env" if args.isolated_acceptance else backend / ".env.test"
    )
    url = values.get("TEST_DATABASE_URL")
    if not url:
        raise RuntimeError(
            "TEST_DATABASE_URL must be explicitly configured in the selected environment"
        )
    os.environ["PHASE12_ISOLATED_ACCEPTANCE"] = "1" if args.isolated_acceptance else "0"
    config = configured_storage(url, args.checkpoint_schema)
    # Clear inherited PGOPTIONS: namespace selection is explicit in the URL.
    # Environment changes affect this test process only, never persisted config.
    os.environ.pop("PGOPTIONS", None)
    os.environ.update({key: str(value) for key, value in values.items() if value is not None})
    os.environ.update(
        DATABASE_URL=config.routed_url,
        TEST_DATABASE_URL=url,
        APP_ENV="test",
        PHASE12_CHECKPOINT_SCHEMA=args.checkpoint_schema,
        PHASE12_EVIDENCE_DIR=str(args.evidence_dir.resolve()),
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        LLM_LIVE_TESTS="false",
        EVALUATION_LIVE="false",
        LLM_API_KEY="",
    )
    # A developer .env can turn traffic controls on. The acceptance env file
    # did not opt in. Leave an explicit acceptance choice alone, and otherwise
    # keep the test default so one shared sqlite budget cannot fail later cases.
    if "TRAFFIC_CONTROLS_ENABLED" not in values:
        os.environ["TRAFFIC_CONTROLS_ENABLED"] = "false"
    os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-do-not-use-in-production")
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mediflow-phase12-files-") as file_storage:
        os.environ["FILE_STORAGE_ROOT"] = file_storage
        config.validate()
        import pytest

        selected = [str(backend / "tests/test_orchestration_unit.py")]
        if args.suite == "regression":
            selected = [str(backend / "tests")]
        elif args.suite == "security":
            selected = [
                str(backend / "phase12_e2e/test_security_api.py"),
                str(backend / "phase12_e2e/test_p0_unit.py"),
                str(backend / "phase12_e2e/test_security_ai.py"),
                str(backend / "phase12_e2e/test_security_surface.py"),
                str(backend / "tests/test_documentation_agent.py"),
                str(backend / "tests/test_workflow_action_unit.py"),
            ]
            if args.security_surface_only:
                selected = [str(backend / "phase12_e2e/test_security_surface.py")]
        elif args.suite == "connected":
            selected = [
                str(backend / "phase12_e2e/test_connected.py"),
                *selected,
                str(backend / "tests/test_regeneration_policy.py"),
                str(backend / "tests/test_workflow_action_unit.py"),
            ]
        else:
            selected.insert(0, str(backend / "phase12_e2e/test_lifecycle.py"))
        (args.evidence_dir / "selection.json").write_text(
            json.dumps(
                {
                    "suite": args.suite,
                    "match": args.match,
                    "isolated_acceptance": args.isolated_acceptance,
                    "checkpoint_schema": args.checkpoint_schema,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return pytest.main(
            [
                "--noconftest",
                "-p",
                "phase12_e2e.fixtures",
                *(["-p", "phase12_e2e.regression_fixtures"] if args.suite == "regression" else []),
                "-p",
                "no:cacheprovider",
                "-q",
                "--tb=short",
                *(["-k", args.match] if args.match else []),
                f"--junitxml={args.evidence_dir / (args.suite + '.xml')}",
                *selected,
            ]
        )


if __name__ == "__main__":
    raise SystemExit(main())
