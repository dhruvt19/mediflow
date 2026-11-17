"""Inventory local Docker volumes read-only; no database server starts or writes."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


def main() -> None:
    image = json.loads(
        subprocess.check_output(["docker", "inspect", "mediflow-phase12-test-pg"], text=True)
    )[0]["Image"]
    volumes = subprocess.check_output(["docker", "volume", "ls", "-q"], text=True).splitlines()
    containers = json.loads(
        subprocess.check_output(
            [
                "docker",
                "inspect",
                *subprocess.check_output(["docker", "ps", "-aq"], text=True).splitlines(),
            ],
            text=True,
        )
    )
    report = []
    for volume in volumes:
        version = (
            subprocess.check_output(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--read-only",
                    "--mount",
                    f"type=volume,src={volume},dst=/source,readonly",
                    "--entrypoint",
                    "sh",
                    image,
                    "-ec",
                    "if test -f /source/PG_VERSION; then cat /source/PG_VERSION; fi",
                ],
                text=True,
            ).strip()
            or None
        )
        attached = [
            {"name": item["Name"], "created": item["Created"], "running": item["State"]["Running"]}
            for item in containers
            if any(mount.get("Name") == volume for mount in item["Mounts"])
        ]
        control = {}
        if version == "16":
            raw = subprocess.check_output(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "--read-only",
                    "--mount",
                    f"type=volume,src={volume},dst=/source,readonly",
                    "--entrypoint",
                    "pg_controldata",
                    image,
                    "/source",
                ],
                text=True,
            )
            selected = {
                "Database system identifier",
                "Database cluster state",
                "Time of latest checkpoint",
            }
            control = {
                key.strip(): value.strip()
                for line in raw.splitlines()
                if ":" in line
                for key, value in [line.split(":", 1)]
                if key.strip() in selected
            }
        report.append(
            {
                "volume": volume,
                "postgres_major": version,
                "control": control,
                "containers": attached,
            }
        )
    output = (
        Path(__file__).resolve().parents[2] / "audit/2026-11-02/evidence/mf45-volume-inventory.json"
    )
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "volumes": len(report),
                "postgres_volumes": sum(item["postgres_major"] is not None for item in report),
            }
        )
    )


if __name__ == "__main__":
    main()
