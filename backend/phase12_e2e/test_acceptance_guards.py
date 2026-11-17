"""The isolated acceptance option never broadens the protected database guard."""

from __future__ import annotations

import asyncio
import json
from copy import deepcopy
from unittest.mock import Mock

import httpx
import pytest

from phase12_e2e import acceptance_storage
from phase12_e2e.acceptance_storage import AcceptanceStorageConfig, configured_storage
from phase12_e2e.storage import StorageConfig

URL = "postgresql+psycopg://acceptance:unused@127.0.0.1:5560/mediflow_acceptance"


def test_original_guard_rejects_isolated_target_even_when_opted_in(monkeypatch):
    monkeypatch.setenv("PHASE12_ISOLATED_ACCEPTANCE", "1")
    with pytest.raises(ValueError, match="Only 127.0.0.1:5543"):
        StorageConfig(URL, "phase12_acceptance")


def test_selection_defaults_to_the_original_guard(monkeypatch):
    monkeypatch.delenv("PHASE12_ISOLATED_ACCEPTANCE", raising=False)
    with pytest.raises(ValueError, match="Only 127.0.0.1:5543"):
        configured_storage(URL, "phase12_acceptance")


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://unused@127.0.0.1:5543/mediflow_test",
        "postgresql+psycopg://unused@127.0.0.1:5545/mediflow_recovery",
        URL.replace("127.0.0.1", "localhost"),
    ],
)
def test_acceptance_guard_refuses_other_targets_before_contact(url, monkeypatch):
    connect = Mock(side_effect=AssertionError("Unexpected database contact"))
    monkeypatch.setattr(acceptance_storage.psycopg, "connect", connect)
    with pytest.raises(ValueError, match="Only the dedicated acceptance"):
        AcceptanceStorageConfig(url, "phase12_acceptance")
    connect.assert_not_called()


@pytest.mark.parametrize("change", ["id", "image", "label", "binding", "volume", "stopped"])
def test_acceptance_guard_checks_identity_before_database_contact(change, monkeypatch):
    info = {
        "Id": "owned",
        "Image": "image",
        "State": {"Running": True},
        "Config": {"Labels": {"com.mediflow.purpose": "guarded-acceptance"}},
        "HostConfig": {"PortBindings": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5560"}]}},
        "Mounts": [{"Name": acceptance_storage.VOLUME, "Destination": "/var/lib/postgresql/data"}],
    }
    damaged = deepcopy(info)
    if change == "id":
        damaged["Id"] = "other"
    elif change == "image":
        damaged["Image"] = "other"
    elif change == "label":
        damaged["Config"]["Labels"] = {}
    elif change == "binding":
        damaged["HostConfig"]["PortBindings"]["5432/tcp"][0]["HostIp"] = "0.0.0.0"
    elif change == "volume":
        damaged["Mounts"][0]["Name"] = "mediflow_phase12_test_data"
    else:
        damaged["State"]["Running"] = False
    monkeypatch.setattr(
        acceptance_storage.Path,
        "read_text",
        lambda *args, **kwargs: json.dumps(
            {
                "container_id": "owned",
                "image_id": "image",
                "system_identifier": "synthetic",
            }
        ),
    )
    monkeypatch.setattr(
        acceptance_storage.subprocess, "check_output", lambda *args, **kwargs: json.dumps([damaged])
    )
    connect = Mock(side_effect=AssertionError("Unexpected database contact"))
    monkeypatch.setattr(acceptance_storage.psycopg, "connect", connect)
    with pytest.raises(RuntimeError, match="identity, binding or mount mismatch"):
        AcceptanceStorageConfig(URL, "phase12_acceptance")
    connect.assert_not_called()


def test_real_external_http_is_blocked(phase12_external_transport_guard):
    with (
        httpx.Client() as client,
        pytest.raises(AssertionError, match="External HTTP transport is forbidden"),
    ):
        client.get("https://example.invalid/never-send")


def test_real_external_async_http_is_blocked(phase12_external_transport_guard):
    async def request():
        async with httpx.AsyncClient() as client:
            with pytest.raises(AssertionError, match="External HTTP transport is forbidden"):
                await client.get("https://example.invalid/never-send")

    asyncio.run(request())


def test_mock_model_http_remains_available(phase12_external_transport_guard):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"synthetic": True}))
    with httpx.Client(transport=transport) as client:
        assert client.post("https://example.invalid/fake-model").json() == {"synthetic": True}
