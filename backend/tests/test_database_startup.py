"""Startup and readiness safeguards (Stage 2 R5). No database is opened here."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import health
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import StructuredFormatter
from app.db import startup
from app.db.safety import ProtectedDatabaseError

SECRET = "synthetic-startup-secret"
URL = f"postgresql+psycopg://stage2:{SECRET}@127.0.0.1:5561/mediflow_stage2"


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0]

    def __iter__(self):
        return iter(self._rows)


class _Connection:
    def __init__(self, revisions, *, has_table=True, sysid_error=False, privileged=False):
        self._revisions = revisions
        self._has_table = has_table
        self._sysid_error = sysid_error
        self._privileged = privileged
        self.statements: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        self.statements.append(sql)
        if "server_version" in sql:
            return _Rows([("16.4",)])
        if "pg_control_system" in sql:
            if self._sysid_error:
                raise psycopg.errors.InsufficientPrivilege("denied")
            return _Rows([("7311111111111111111",)])
        if "to_regclass" in sql:
            return _Rows([(self._has_table,)])
        if "alembic_version" in sql:
            return _Rows([(revision,) for revision in self._revisions])
        if "rolsuper" in sql:  # AUD-039 least-privilege check (read-only)
            return _Rows([(self._privileged,)])
        raise AssertionError(f"unexpected statement: {sql}")


def _connect_with(monkeypatch, connection):
    calls = []

    def fake_connect(dsn, **kwargs):
        calls.append((dsn, kwargs))
        return connection

    monkeypatch.setattr(startup.psycopg, "connect", fake_connect)
    return calls


def test_protected_port_is_refused_before_any_connection(monkeypatch):
    calls = _connect_with(monkeypatch, _Connection(startup.expected_schema_heads()))
    with pytest.raises(ProtectedDatabaseError):
        startup.verify_database_at_head(URL.replace("5561", "5543"))
    assert calls == []


def test_database_at_head_returns_credential_free_identity(monkeypatch):
    heads = startup.expected_schema_heads()
    connection = _Connection(heads)
    calls = _connect_with(monkeypatch, connection)

    identity = startup.verify_database_at_head(URL)

    assert identity.target == "127.0.0.1:5561/mediflow_stage2"
    assert identity.schema_revision == ",".join(sorted(heads))
    assert identity.system_identifier == "7311111111111111111"
    assert SECRET not in repr(identity.as_log_extra())
    assert calls[0][1]["autocommit"] is True
    assert all(sql.lstrip().upper().startswith(("SELECT", "SHOW")) for sql in connection.statements)


def test_identity_tolerates_an_unprivileged_role(monkeypatch):
    _connect_with(monkeypatch, _Connection(startup.expected_schema_heads(), sysid_error=True))
    assert startup.verify_database_at_head(URL).system_identifier is None


@pytest.mark.parametrize(
    ("revisions", "has_table"),
    [(set(), False), ({"0000000000aa"}, True), (set(), True)],
    ids=["no-alembic-table", "old-revision", "empty-version-table"],
)
def test_wrong_schema_revision_fails_startup(monkeypatch, revisions, has_table):
    _connect_with(monkeypatch, _Connection(revisions, has_table=has_table))
    with pytest.raises(startup.DatabaseStartupError, match="alembic upgrade head") as error:
        startup.verify_database_at_head(URL)
    assert SECRET not in str(error.value)


def test_unreachable_database_fails_without_leaking_credentials(monkeypatch):
    def refuse(dsn, **kwargs):
        raise psycopg.OperationalError(f"connection failed: {dsn}")

    monkeypatch.setattr(startup.psycopg, "connect", refuse)
    with pytest.raises(startup.DatabaseStartupError) as error:
        startup.verify_database_at_head(URL)
    assert "127.0.0.1:5561/mediflow_stage2" in str(error.value)
    assert SECRET not in str(error.value)
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_refusal_is_visible_in_structured_logs_without_credentials(monkeypatch, caplog):
    _connect_with(monkeypatch, _Connection(set(), has_table=False))
    with (
        caplog.at_level(logging.ERROR, logger=startup.logger.name),
        pytest.raises(startup.DatabaseStartupError),
    ):
        startup.verify_database_at_head(URL)
    line = json.loads(StructuredFormatter().format(caplog.records[-1]))
    assert line["event"] == "database.startup.refused"
    assert line["error_category"] == "schema_revision_mismatch"
    assert line["database_target"] == "127.0.0.1:5561/mediflow_stage2"
    assert SECRET not in json.dumps(line)


def _ready_client(database_ready: bool | None, monkeypatch) -> TestClient:
    monkeypatch.setattr(health, "get_traffic_controls", lambda: None)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    if database_ready is not None:
        app.state.graph_runtime = SimpleNamespace(database_ready=lambda: database_ready)
    return TestClient(app)


def test_ready_reports_database_when_reachable(monkeypatch):
    response = _ready_client(True, monkeypatch).get("/api/v1/ready")
    assert response.status_code == 200
    assert response.json() == {"database": "ready", "usage_controls": "disabled"}


def test_ready_is_unavailable_while_health_stays_live(monkeypatch):
    client = _ready_client(False, monkeypatch)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert "database_unavailable" in response.text
    assert client.get("/api/v1/health").status_code == 200


def test_ready_without_a_runtime_keeps_the_usage_contract(monkeypatch):
    response = _ready_client(None, monkeypatch).get("/api/v1/ready")
    assert response.json() == {"usage_controls": "disabled"}
