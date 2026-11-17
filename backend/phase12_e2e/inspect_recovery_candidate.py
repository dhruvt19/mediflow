"""Cold-clone a stopped candidate volume into a new isolated validation server."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RecoveryCandidate:
    """Never initialize, start or write to the donor container/volume."""

    donor: str = "mediflow-demo-pg"
    destination_volume: str = "mediflow_backup_validation_20261102"
    destination_container: str = "mediflow-backup-validation-20261102"
    port: int = 5546
    evidence_name: str = "mf45-candidate.json"

    def run(self) -> None:
        if self.port not in range(5546, 5554) or self.port == 5547:
            raise ValueError("Only isolated validation ports are permitted")
        if not self.destination_volume.startswith("mediflow_backup_validation_"):
            raise ValueError("Destination must be a new backup-validation volume")
        if not self.destination_container.startswith("mediflow-backup-validation-"):
            raise ValueError("Destination must be a new backup-validation container")
        inspected = json.loads(
            subprocess.check_output(["docker", "inspect", self.donor], text=True)
        )[0]
        if inspected["State"]["Running"]:
            raise RuntimeError("Donor must already be stopped; no donor mutation allowed")
        source = next(
            m for m in inspected["Mounts"] if m["Destination"] == "/var/lib/postgresql/data"
        )
        for kind, name in [
            ("volume", self.destination_volume),
            ("container", self.destination_container),
        ]:
            if (
                subprocess.run(["docker", kind, "inspect", name], capture_output=True).returncode
                == 0
            ):
                raise RuntimeError("Validation destination already exists")
        image = inspected["Image"]
        prefix = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--mount",
            f"type=volume,src={source['Name']},dst=/source,readonly",
        ]
        version = subprocess.check_output(
            prefix + ["--entrypoint", "cat", image, "/source/PG_VERSION"], text=True
        ).strip()
        if version != "16":
            raise RuntimeError("Candidate is not PostgreSQL 16")
        subprocess.run(
            [
                "docker",
                "volume",
                "create",
                "--label",
                "com.mediflow.purpose=backup-validation",
                self.destination_volume,
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            prefix
            + [
                "--mount",
                f"type=volume,src={self.destination_volume},dst=/restore",
                "--entrypoint",
                "/bin/sh",
                image,
                "-ec",
                'test -z "$(ls -A /restore)"; ' "tar -cf - -C /source . | tar -xf - -C /restore",
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                self.destination_container,
                "--label",
                "com.mediflow.purpose=backup-validation",
                "-p",
                f"127.0.0.1:{self.port}:5432",
                "--mount",
                f"type=volume,src={self.destination_volume},dst=/var/lib/postgresql/data",
                image,
            ],
            capture_output=True,
            check=True,
        )
        evidence = {
            "donor_container": self.donor,
            "donor_volume": source["Name"],
            "donor_created": inspected["Created"],
            "donor_stopped_at": inspected["State"]["FinishedAt"],
            "source_mount_read_only": True,
            "postgres_major": version,
            "clone_container": self.destination_container,
            "clone_volume": self.destination_volume,
            "port": self.port,
            "status": "Candidate clone only; not approved replacement or proven backup",
        }
        output = (
            Path(__file__).resolve().parents[2] / "audit/2026-11-02/evidence" / self.evidence_name
        )
        output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(json.dumps(evidence))


if __name__ == "__main__":
    RecoveryCandidate().run()
