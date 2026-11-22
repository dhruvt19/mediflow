"""Validate a freshly provisioned, receipt-bound acceptance database."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import psycopg
from sqlalchemy.engine import make_url

from phase12_e2e.storage import StorageConfig

PROTECTED_PORTS = frozenset({5432, 5433, 5434, 5543, 5545, *range(5560, 5567)})


class EphemeralStorageConfig(StorageConfig):
    """Require an exact Docker/cluster identity before any fixture can write."""

    receipt_path: Path

    def __init__(self, database_url: str, checkpoint_schema: str, receipt: Path) -> None:
        object.__setattr__(self, "receipt_path", receipt.resolve(strict=True))
        super().__init__(database_url, checkpoint_schema)

    def receipt(self) -> dict[str, Any]:
        """Read only the capability selected explicitly by the provisioner."""
        value = json.loads(self.receipt_path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Invalid test ownership receipt")
        return value

    def __post_init__(self) -> None:
        url = make_url(self.database_url)
        receipt = self.receipt()
        run_id = receipt.get("run_id", "")
        port = receipt.get("port")
        if not re.fullmatch(r"[a-f0-9]{16}", run_id):
            raise ValueError("Invalid ephemeral environment identifier")
        if (
            not isinstance(port, int)
            or not 20000 <= port <= 65535
            or port in PROTECTED_PORTS
            or url.drivername != "postgresql+psycopg"
            or (url.host, url.port, url.database, url.username)
            != ("127.0.0.1", port, "mediflow_stage2_test", "stage2")
            or self.checkpoint_schema
            not in {
                "phase12_stage2_" + run_id,
                "phase12_stage2_" + run_id + "_missing_probe",
            }
            or receipt.get("container_name") != "mediflow-stage2-" + run_id + "-db"
        ):
            raise ValueError("Database target does not match owned ephemeral resources")
        self.verify_container()

    def missing_namespace_probe(self) -> EphemeralStorageConfig:
        """Probe only a missing child namespace of the same receipt-bound database."""
        return type(self)(
            self.database_url,
            "phase12_stage2_" + self.receipt()["run_id"] + "_missing_probe",
            self.receipt_path,
        )

    def verify_container(self) -> None:
        """Refuse identity, label, mount, binding and image substitution."""
        receipt = self.receipt()
        run_id = receipt.get("run_id", "")
        container_name = receipt.get("container_name", "")
        if (
            not re.fullmatch(r"[a-f0-9]{16}", run_id)
            or container_name != "mediflow-stage2-" + run_id + "-db"
        ):
            raise ValueError("Docker inspection requires a valid owned container name")
        result = subprocess.run(
            ["docker", "inspect", "--", container_name],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        info = json.loads(result.stdout)[0]
        if (
            info["Id"] != receipt["container_id"]
            or info["Image"] != receipt["image_id"]
            or not info["State"]["Running"]
            or info["Config"]["Labels"].get("com.mediflow.engineering-run") != receipt["run_id"]
            or info["Config"]["Labels"].get("com.mediflow.purpose") != "stage2-ephemeral"
            or info["HostConfig"]["PortBindings"].get("5432/tcp")
            != [{"HostIp": "127.0.0.1", "HostPort": str(receipt["port"])}]
            or info["HostConfig"].get("Tmpfs", {}).get("/var/lib/postgresql/data") is None
            or any(m["Type"] in {"bind", "volume"} for m in info["Mounts"])
        ):
            raise RuntimeError("Ephemeral container ownership validation failed")

    def validate_cluster_identity(self) -> None:
        """Verify container and live cluster ownership before any schema lifecycle."""
        self.verify_container()
        with psycopg.connect(self.dsn, connect_timeout=5) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            identifier = connection.execute(
                "SELECT system_identifier::text FROM pg_control_system()"
            ).fetchone()[0]
            if identifier != self.receipt()["system_identifier"]:
                raise RuntimeError("Ephemeral PostgreSQL cluster identity mismatch")

    def validate(self) -> None:
        """Verify the running cluster, then reuse all existing schema invariants."""
        self.validate_cluster_identity()
        super().validate()
