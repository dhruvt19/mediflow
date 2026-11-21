"""Prove real quality tools and evidence guards fail on bounded bad inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class NegativeGateRunner:
    """Retain original failures and require their specific diagnostic, not just an exit."""

    evidence: Path
    results: list[dict[str, object]] = field(default_factory=list)

    def check(
        self,
        name: str,
        command: list[str],
        diagnostic: str | tuple[str, ...],
        *,
        cwd: Path = ROOT / "backend",
        stdin: str | None = None,
        expected_exit: tuple[int, ...] = (1, 2),
    ) -> None:
        """Fail if the checker is missing, unexpectedly green or fails for another reason."""
        result = subprocess.run(
            command,
            cwd=cwd,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        output = result.stdout + result.stderr
        self.evidence.mkdir(parents=True, exist_ok=True)
        log = self.evidence / f"{name}.log"
        log.write_text(output, encoding="utf-8")
        diagnostics = (diagnostic,) if isinstance(diagnostic, str) else diagnostic
        correct = result.returncode in expected_exit and any(item in output for item in diagnostics)
        self.results.append(
            {
                "gate": name,
                "status": "PASS" if correct else "FAIL",
                "observed_exit": result.returncode,
                "required_diagnostic": diagnostic,
                "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            }
        )
        if not correct:
            raise RuntimeError(f"Negative gate {name} did not exhibit its expected failure")

    def run(self) -> None:
        """Exercise tools using temporary files; never alter application source."""
        frontend = ROOT / "frontend"
        node = "node"
        with tempfile.TemporaryDirectory(prefix="mediflow-negative-") as temporary:
            directory = Path(temporary)
            ts = directory / "failure.ts"
            ts.write_text(
                'export const value: number = "deliberate type error";\n', encoding="utf-8"
            )
            self.check(
                "typescript",
                [
                    node,
                    "node_modules/typescript/bin/tsc",
                    "--noEmit",
                    "--skipLibCheck",
                    "--types",
                    "node",
                    str(ts),
                ],
                "TS2322",
                cwd=frontend,
            )
            self.check(
                "eslint",
                [
                    node,
                    "node_modules/eslint/bin/eslint.js",
                    "--stdin",
                    "--stdin-filename",
                    "components/EngineeringNegative.tsx",
                ],
                "react-hooks/rules-of-hooks",
                cwd=frontend,
                stdin=(
                    "export function Broken() { "
                    "if (Math.random()) { useState(0); } return null; }\n"
                ),
            )
            fixture = frontend / "tests" / ("engineering-negative-" + uuid.uuid4().hex + ".test.ts")
            payload = (
                'import { it, expect } from "vitest";\n'
                'it("deliberate gate failure", () => expect(1).toBe(2));\n'
            )
            with fixture.open("x", encoding="utf-8") as stream:
                stream.write(payload)
            try:
                self.check(
                    "vitest",
                    [
                        node,
                        "node_modules/vitest/vitest.mjs",
                        "run",
                        str(fixture),
                        "--pool=threads",
                        "--maxWorkers=1",
                    ],
                    "deliberate gate failure",
                    cwd=frontend,
                )
            finally:
                if fixture.read_text(encoding="utf-8") != payload:
                    raise RuntimeError("Temporary fixture changed; refusing to remove another edit")
                fixture.unlink()
            self.check(
                "ruff-lint",
                [sys.executable, "-m", "ruff", "check", "--stdin-filename", "failure.py", "-"],
                "F401",
                stdin="import nonexistent_unused_module\n",
            )
            bad_format = directory / "bad_format.py"
            bad_format.write_text("value= { 'one':1}\n", encoding="utf-8")
            self.check(
                "ruff-format",
                [
                    sys.executable,
                    "-m",
                    "ruff",
                    "format",
                    "--check",
                    "--config",
                    "pyproject.toml",
                    str(bad_format),
                ],
                "reformatted",
            )
            wrong_type = directory / "typing_failure.py"
            wrong_type.write_text(
                "from app.rag.contracts import EmbeddingClient\n"
                "def broken(client: EmbeddingClient) -> None:\n"
                "    client.embed_query(123)\n",
                encoding="utf-8",
            )
            self.check(
                "backend-typing",
                [sys.executable, "-m", "mypy", "--config-file", "pyproject.toml", str(wrong_type)],
                "arg-type",
            )
            self.check(
                "import-integrity",
                [sys.executable, "-c", "import mediflow_deliberately_missing_dependency_7c8a"],
                "ModuleNotFoundError",
            )
            pytest = [
                sys.executable,
                "-m",
                "pytest",
                "--noconftest",
                "-p",
                "no:cacheprovider",
                "-q",
            ]
            assertion = directory / "test_assertion.py"
            assertion.write_text("def test_failure():\n    assert False\n", encoding="utf-8")
            self.check("pytest-assertion", [*pytest, str(assertion)], "AssertionError")
            skipped = directory / "test_skip.py"
            skipped.write_text(
                'import pytest\n@pytest.mark.skip(reason="injected unexpected skip")\n'
                "def test_missing():\n    pass\n",
                encoding="utf-8",
            )
            self.check(
                "unexpected-skip",
                [*pytest, "-p", "ci_offline_guard", str(skipped)],
                "FAIL: unexpected offline test skips",
            )
            unavailable = directory / "test_service.py"
            unavailable.write_text(
                "import socket\ndef test_required_service():\n"
                '    socket.create_connection(("127.0.0.1",9), timeout=0.2)\n',
                encoding="utf-8",
            )
            self.check(
                "required-service",
                [*pytest, str(unavailable)],
                ("ConnectionRefusedError", "TimeoutError"),
                expected_exit=(1,),
            )
            self.check(
                "missing-release-evidence",
                [
                    sys.executable,
                    str(ROOT / "scripts/engineering_gates.py"),
                    "release",
                    str(directory / "missing.json"),
                    "--head",
                    "a" * 40,
                ],
                '"status": "FAIL"',
            )
            empty = directory / "empty.xml"
            empty.write_text('<testsuite tests="0"/>', encoding="utf-8")
            self.check(
                "empty-mandatory-suite",
                [sys.executable, str(ROOT / "scripts/engineering_gates.py"), "junit", str(empty)],
                '"status": "FAIL"',
            )


def main() -> int:
    """Return failure if even one expected gate failure cannot be demonstrated."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    runner = NegativeGateRunner(args.evidence_dir.resolve())
    try:
        runner.run()
    finally:
        runner.evidence.mkdir(parents=True, exist_ok=True)
        (runner.evidence / "results.json").write_text(
            json.dumps(runner.results, indent=2), encoding="utf-8"
        )
    print(json.dumps({"status": "PASS", "negative_cases": len(runner.results)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
