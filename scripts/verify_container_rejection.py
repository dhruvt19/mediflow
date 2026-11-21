"""Run real image entrypoints with invalid synthetic production settings."""

from __future__ import annotations

import json
import subprocess
import tempfile

from stage4_ops import ROOT, values


def main() -> None:
    private = values()
    base = {
        "APP_ENV": "production",
        "JWT_SECRET_KEY": private["JWT_SECRET_KEY"],
        "TRAFFIC_KEY_SECRET": private["TRAFFIC_KEY_SECRET"],
        "DATABASE_URL": "postgresql+psycopg://stage4:"
        + private["POSTGRES_PASSWORD"]
        + "@127.0.0.1:9/mediflow_stage4",
        "LLM_API_KEY": "",
    }
    cases = {
        "missing-jwt": {"JWT_SECRET_KEY": None},
        "placeholder-jwt": {"JWT_SECRET_KEY": "replace-with-a-long-random-secret"},
        "missing-traffic": {"TRAFFIC_KEY_SECRET": None},
        "placeholder-traffic": {"TRAFFIC_KEY_SECRET": "replace-with-a-long-random-secret"},
        "missing-database": {"DATABASE_URL": None},
        "default-database-password": {
            "DATABASE_URL": "postgresql+psycopg://stage4:postgres@127.0.0.1:9/mediflow_stage4"
        },
        "invalid-database": {"DATABASE_URL": "invalid"},
        "unreachable-database": {},
    }
    results = []
    evidence = ROOT / "audit/2026-11-18/stage4-current"
    for name, overrides in cases.items():
        config = {**base, **overrides}
        with tempfile.NamedTemporaryFile(
            mode="w", dir=ROOT / "secrets", suffix=".env", delete=False
        ) as temporary:
            for key, value in config.items():
                if value is not None:
                    temporary.write(f"{key}={value}\n")
        from pathlib import Path

        path = Path(temporary.name)
        try:
            result = subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--env-file",
                    str(path),
                    "mediflow-api:stage4-verified",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=90,
            )
        finally:
            path.unlink()
        output = result.stdout + result.stderr
        assert result.returncode != 0, name + " unexpectedly started"
        assert not any(value in output for value in private.values()), "Secret leaked into logs"
        evidence.joinpath(f"rejection-{name}.log").write_text(output, encoding="utf-8")
        results.append({"case": name, "status": "PASS", "exit": result.returncode})
        evidence.joinpath("container-rejection.json").write_text(json.dumps(results, indent=2))
        print(f"PASS: {name}, exit={result.returncode}", flush=True)


if __name__ == "__main__":
    main()
