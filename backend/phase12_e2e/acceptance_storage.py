"""Explicit isolated acceptance target; the historical StorageConfig guard stays strict."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from phase12_e2e.storage import StorageConfig

PRIVATE = Path.home() / ".codex" / "mediflow-acceptance-20261102"
CONTAINER = "mediflow-acceptance-20261102"
VOLUME = "mediflow_acceptance_20261102"
TARGET = ("127.0.0.1", 5560, "mediflow_acceptance")


class AcceptanceStorageConfig(StorageConfig):
    """Reuse all preservation checks with one separately verified Docker identity."""

    def __post_init__(self) -> None:
        url = make_url(self.database_url)
        if (url.host, url.port, url.database) != TARGET or url.username != "acceptance":
            raise ValueError("Only the dedicated acceptance database is permitted")
        if url.drivername != "postgresql+psycopg":
            raise ValueError("Acceptance requires postgresql+psycopg")
        if not re.fullmatch(r"phase12_[a-z0-9_]+", self.checkpoint_schema):
            raise ValueError("An existing Phase-12 checkpoint namespace is required")
        identity = json.loads((PRIVATE / "identity.json").read_text())
        info = json.loads(subprocess.check_output(["docker", "inspect", CONTAINER], text=True))[0]
        binding = info["HostConfig"]["PortBindings"].get("5432/tcp")
        if (
            info["Id"] != identity["container_id"]
            or not info["State"]["Running"]
            or info["Image"] != identity["image_id"]
            or info["Config"]["Labels"].get("com.mediflow.purpose") != "guarded-acceptance"
            or binding != [{"HostIp": "127.0.0.1", "HostPort": "5560"}]
            or not any(
                m.get("Name") == VOLUME and m["Destination"] == "/var/lib/postgresql/data"
                for m in info["Mounts"]
            )
        ):
            raise RuntimeError("Acceptance container identity, binding or mount mismatch")

    def validate(self) -> None:
        identity = json.loads((PRIVATE / "identity.json").read_text())
        with psycopg.connect(self.dsn, connect_timeout=5) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            actual = conn.execute(
                "SELECT system_identifier::text FROM pg_control_system()"
            ).fetchone()[0]
            if actual != identity["system_identifier"]:
                raise RuntimeError("Acceptance PostgreSQL cluster identity mismatch")
        super().validate()


def configured_storage(database_url: str, checkpoint_schema: str) -> StorageConfig:
    """Selecting acceptance is explicit; the original guard is never bypassed."""
    receipt = os.environ.get("PHASE12_EPHEMERAL_RECEIPT")
    if receipt:
        from phase12_e2e.ephemeral_storage import EphemeralStorageConfig

        return EphemeralStorageConfig(database_url, checkpoint_schema, Path(receipt))
    config_type = (
        AcceptanceStorageConfig
        if os.environ.get("PHASE12_ISOLATED_ACCEPTANCE") == "1"
        else StorageConfig
    )
    return config_type(database_url, checkpoint_schema)
