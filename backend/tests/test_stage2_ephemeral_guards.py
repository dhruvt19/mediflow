"""Ensure new acceptance capabilities cannot redirect fixtures to shared storage."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock

import pytest

from phase12_e2e import ephemeral_storage
from phase12_e2e.ephemeral_storage import EphemeralStorageConfig

RUN = "0123456789abcdef"
URL = "postgresql+psycopg://stage2:synthetic@127.0.0.1:42424/mediflow_stage2_test"
SCHEMA = "phase12_stage2_" + RUN


@pytest.fixture
def receipt(tmp_path: Path) -> Path:
    path = tmp_path / "identity.json"
    path.write_text(
        json.dumps(
            {
                "run_id": RUN,
                "port": 42424,
                "container_name": f"mediflow-stage2-{RUN}-db",
                "container_id": "owned-id",
                "image_id": "pinned-image",
                "system_identifier": "owned-cluster",
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("port", [5432, 5433, 5434, 5543, 5545, 5560, 5565, 5566])
def test_protected_targets_rejected_before_docker_or_database(
    receipt: Path, monkeypatch: pytest.MonkeyPatch, port: int
) -> None:
    docker = Mock(side_effect=AssertionError("Unexpected Docker contact"))
    database = Mock(side_effect=AssertionError("Unexpected database contact"))
    monkeypatch.setattr(ephemeral_storage.subprocess, "run", docker)
    monkeypatch.setattr(ephemeral_storage.psycopg, "connect", database)
    with pytest.raises(ValueError):
        EphemeralStorageConfig(URL.replace(":42424/", f":{port}/"), SCHEMA, receipt)
    docker.assert_not_called()
    database.assert_not_called()


@pytest.mark.parametrize(
    "change", ["id", "image", "purpose", "run", "binding", "persistent", "stopped"]
)
def test_substituted_resources_rejected_before_database(
    receipt: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    original = {
        "Id": "owned-id",
        "Image": "pinned-image",
        "State": {"Running": True},
        "Config": {
            "Labels": {
                "com.mediflow.purpose": "stage2-ephemeral",
                "com.mediflow.engineering-run": RUN,
            }
        },
        "HostConfig": {
            "PortBindings": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "42424"}]},
            "Tmpfs": {"/var/lib/postgresql/data": "rw,mode=0700"},
        },
        "Mounts": [{"Type": "tmpfs", "Destination": "/var/lib/postgresql/data"}],
    }
    damaged = deepcopy(original)
    if change == "id":
        damaged["Id"] = "other-id"
    elif change == "image":
        damaged["Image"] = "other-image"
    elif change == "purpose":
        damaged["Config"]["Labels"]["com.mediflow.purpose"] = "shared"
    elif change == "run":
        damaged["Config"]["Labels"]["com.mediflow.engineering-run"] = "other-run"
    elif change == "binding":
        damaged["HostConfig"]["PortBindings"]["5432/tcp"][0]["HostIp"] = "0.0.0.0"
    elif change == "persistent":
        damaged["Mounts"] = [{"Type": "volume", "Name": "shared-data"}]
    else:
        damaged["State"]["Running"] = False
    monkeypatch.setattr(
        ephemeral_storage.subprocess,
        "run",
        lambda *args, **kwargs: CompletedProcess(args[0], 0, json.dumps([damaged]), ""),
    )
    database = Mock(side_effect=AssertionError("Unexpected database contact"))
    monkeypatch.setattr(ephemeral_storage.psycopg, "connect", database)
    with pytest.raises(RuntimeError, match="ownership"):
        EphemeralStorageConfig(URL, SCHEMA, receipt)
    database.assert_not_called()


def test_missing_receipt_refuses_configuration(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        EphemeralStorageConfig(URL, SCHEMA, tmp_path / "missing.json")
