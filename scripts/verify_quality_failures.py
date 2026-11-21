"""Run deliberate failures in temporary files, without changing tracked source."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
EVIDENCE = ROOT / "audit/2026-11-18/stage4-current"


def main() -> None:
    results = []

    def check(name: str, args: list[str], *, stdin: str | None = None) -> None:
        result = subprocess.run(
            args,
            cwd=FRONTEND,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert result.returncode in (1, 2), f"{name}: expected quality failure"
        (EVIDENCE / f"negative-{name}.log").write_text(
            result.stdout + result.stderr, encoding="utf-8"
        )
        results.append({"check": name, "exit": result.returncode, "status": "PASS"})

    with tempfile.TemporaryDirectory(prefix="mediflow-gates-") as directory:
        path = Path(directory)
        ts = path / "failure.ts"
        ts.write_text('export const value: number = "deliberate type error";\n')
        check(
            "typescript",
            [
                "node",
                "node_modules/typescript/bin/tsc",
                "--noEmit",
                "--skipLibCheck",
                "--types",
                "node",
                str(ts),
            ],
        )
        check(
            "eslint",
            [
                "node",
                "node_modules/eslint/bin/eslint.js",
                "--stdin",
                "--stdin-filename",
                "components/Stage4Negative.tsx",
            ],
            stdin="export function Broken() { if (Math.random()) { useState(0); } return null; }\n",
        )
        vitest = FRONTEND / "tests/stage4-negative.test.ts"
        if vitest.exists():
            raise RuntimeError("Refusing to overwrite an existing test")
        try:
            vitest.write_text(
                'import { it, expect } from "vitest";\n'
                'it("negative gate", () => expect(1).toBe(2));\n'
            )
            check(
                "vitest",
                [
                    "node",
                    "node_modules/vitest/vitest.mjs",
                    "run",
                    str(vitest),
                    "--pool=threads",
                    "--maxWorkers=2",
                ],
            )
        finally:
            vitest.unlink(missing_ok=True)
        ruff = str(ROOT / "backend/.venv/Scripts/ruff.exe")
        check(
            "ruff-lint",
            [ruff, "check", "--stdin-filename", "failure.py", "-"],
            stdin="import nonexistent_unused_module\n",
        )
        check(
            "ruff-format",
            [ruff, "format", "--check", "--stdin-filename", "failure.py", "-"],
            stdin="value= { 'one':1}\n",
        )
        test = path / "test_failure.py"
        test.write_text("def test_negative_gate():\n    assert False\n")
        check("pytest", [sys.executable, "-m", "pytest", "--noconftest", "-q", str(test)])
    EVIDENCE.joinpath("negative-gates.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results))


if __name__ == "__main__":
    main()
