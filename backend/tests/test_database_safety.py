"""Protected-database guard (Stage 1 R1). Never contacts a database.

Run with ``--noconftest``: while ``.env.test`` points at port 5543 the shared
conftest refuses the whole session, which is the behavior proven below.

    .venv/Scripts/python.exe -m pytest --noconftest -p no:cacheprovider -q \
        tests/test_database_safety.py
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from app.db.safety import (
    PROTECTED_DATABASE_PORTS,
    DatabaseTargetError,
    ProtectedDatabaseError,
    ensure_unprotected_database,
    resolve_database_target,
)

BACKEND = Path(__file__).resolve().parents[1]
SECRET = "Pr0tected-Not-A-Real-Password"
USER = "guard_probe_user"
LEGACY_TEST_URL = f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5543/mediflow_test"
NO_ENV: dict[str, str] = {}


def _assert_no_credentials(text: str) -> None:
    assert SECRET not in text
    assert USER not in text


@pytest.mark.parametrize(
    "url",
    [
        LEGACY_TEST_URL,
        f"postgresql://{USER}:{SECRET}@localhost:5543/mediflow_test",
        f"postgres://{USER}:{SECRET}@[::1]:5543/mediflow_test",
        f"postgresql+psycopg://{USER}:{SECRET}@db.example.internal:5543/anything",
        # libpq query parameters override the URL authority; a naive URL parse
        # would report port 5432 or no port at all for these.
        f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5432/mediflow_test?port=5543",
        f"postgresql+psycopg://{USER}:{SECRET}@/mediflow_test?host=127.0.0.1&port=5543",
        f"postgresql://{USER}:{SECRET}@127.0.0.1:5432,127.0.0.1:5543/mediflow_test",
        f"host=127.0.0.1 port=5543 dbname=mediflow_test user={USER} password={SECRET}",
    ],
)
def test_protected_port_is_rejected_in_every_url_form(url: str) -> None:
    with pytest.raises(ProtectedDatabaseError) as raised:
        ensure_unprotected_database(url, operation="run a test", environ=NO_ENV)
    message = str(raised.value)
    assert "5543" in message
    assert "Refusing to run a test" in message
    _assert_no_credentials(message)


def test_port_inherited_from_pgport_is_rejected() -> None:
    url = f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1/mediflow_test"
    with pytest.raises(ProtectedDatabaseError):
        ensure_unprotected_database(url, operation="migrate", environ={"PGPORT": "5543"})


def test_explicit_port_takes_precedence_over_pgport() -> None:
    url = f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5545/mediflow_recovery"
    target = ensure_unprotected_database(url, operation="migrate", environ={"PGPORT": "5543"})
    assert target.ports == (5545,)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5545/mediflow_recovery",
            "127.0.0.1:5545/mediflow_recovery",
        ),
        (
            f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5560/mediflow_acceptance",
            "127.0.0.1:5560/mediflow_acceptance",
        ),
        (
            f"postgresql+psycopg://{USER}:{SECRET}@localhost:5433/mediflow_test",
            "localhost:5433/mediflow_test",
        ),
        (f"postgresql+psycopg://{USER}:{SECRET}@localhost/mediflow", "localhost:5432/mediflow"),
        ("postgresql+psycopg:///mediflow", "localhost:5432/mediflow"),
    ],
)
def test_safe_targets_are_accepted(url: str, expected: str) -> None:
    target = ensure_unprotected_database(url, operation="run a test", environ=NO_ENV)
    assert target.describe() == expected
    _assert_no_credentials(target.describe())
    assert not PROTECTED_DATABASE_PORTS.intersection(target.ports)


@pytest.mark.parametrize("url", [None, "", "   "])
def test_missing_url_is_a_clear_configuration_error(url: str | None) -> None:
    with pytest.raises(DatabaseTargetError, match="No database URL is configured") as raised:
        ensure_unprotected_database(url, operation="migrate", environ=NO_ENV)
    assert not isinstance(raised.value, ProtectedDatabaseError)


@pytest.mark.parametrize(
    ("url", "match"),
    [
        (f"mysql://{USER}:{SECRET}@127.0.0.1:3306/mediflow", "Unsupported database URL scheme"),
        (f"not a url {SECRET}", "could not be parsed"),
        (f"postgresql://{USER}:{SECRET}@127.0.0.1:55x3/db", "non-numeric port"),
        (f"postgresql://{USER}:{SECRET}@127.0.0.1/db?service=legacy", "pg_service"),
    ],
)
def test_malformed_or_unverifiable_urls_fail_closed_without_leaking(url: str, match: str) -> None:
    with pytest.raises(DatabaseTargetError, match=match) as raised:
        ensure_unprotected_database(url, operation="migrate", environ=NO_ENV)
    _assert_no_credentials(str(raised.value))
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__ or raised.value.__context__ is None


def test_pgservice_environment_fails_closed() -> None:
    with pytest.raises(DatabaseTargetError, match="pg_service"):
        resolve_database_target("postgresql:///db", environ={"PGSERVICE": "legacy"})


def test_refusal_log_contains_no_credentials(caplog: pytest.LogCaptureFixture) -> None:
    with (
        caplog.at_level(logging.ERROR, logger="app.db.safety"),
        pytest.raises(ProtectedDatabaseError),
    ):
        ensure_unprotected_database(LEGACY_TEST_URL, operation="migrate", environ=NO_ENV)
    [record] = caplog.records
    assert record.event == "database.guard.refused"
    _assert_no_credentials(repr(record.__dict__))


def test_graph_runtime_create_refuses_before_opening_a_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.orchestration import runtime

    pool = Mock(side_effect=AssertionError("connection pool must not be created"))
    monkeypatch.setattr(runtime, "ConnectionPool", pool)
    with pytest.raises(ProtectedDatabaseError, match="LangGraph checkpointer"):
        runtime.GraphRuntime.create(LEGACY_TEST_URL)
    pool.assert_not_called()


def test_graph_runtime_create_still_initializes_safe_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.orchestration import runtime

    pool, saver, factory, ensure = Mock(), Mock(), Mock(), Mock()
    monkeypatch.setattr(runtime, "ConnectionPool", pool)
    monkeypatch.setattr(runtime, "PostgresSaver", saver)
    monkeypatch.setattr(runtime, "GraphFactory", factory)
    monkeypatch.setattr(runtime, "ensure_checkpoint_schema", ensure)
    safe = f"postgresql+psycopg://{USER}:{SECRET}@127.0.0.1:5545/mediflow_recovery"
    runtime.GraphRuntime.create(safe, llm_client=object())
    pool.assert_called_once()
    assert pool.call_args.kwargs["conninfo"].startswith("postgresql://")
    # AUD-047: the schema is verified; creating it is only allowed by default
    # for direct callers (tests). The API passes its own environment's policy.
    ensure.assert_called_once_with(pool.return_value, saver.return_value, allow_setup=True)
    runtime.GraphRuntime.create(safe, llm_client=object(), allow_checkpoint_setup=False)
    assert ensure.call_args.kwargs == {"allow_setup": False}


def _isolated_env(**extra: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("PG") and key not in {"DATABASE_URL", "TEST_DATABASE_URL"}
    }
    env.update(PYTHONPATH=str(BACKEND), LLM_API_KEY="", LLM_LIVE_TESTS="false", **extra)
    return env


def test_plain_pytest_with_legacy_env_test_is_refused_before_collection(tmp_path: Path) -> None:
    """Reproduces the documented legacy layout: ``.env.test`` -> 127.0.0.1:5543.

    The real conftest is copied unchanged; it derives ``.env.test`` from its own
    location. Credentials are fake, so even a guard regression could not write.
    """
    (tmp_path / ".env.test").write_text(f"TEST_DATABASE_URL={LEGACY_TEST_URL}\n", encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    shutil.copy(BACKEND / "tests" / "conftest.py", tests / "conftest.py")
    (tests / "test_body.py").write_text(
        "def test_body():\n    raise AssertionError('TEST BODY RAN')\n", encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", str(tests)],
        cwd=tmp_path,
        env=_isolated_env(),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert "Refusing to run the pytest create_all/drop_all schema lifecycle" in output
    assert "127.0.0.1:5543/mediflow_test" in output
    assert "TEST BODY RAN" not in output
    _assert_no_credentials(output)


@pytest.mark.parametrize("port", [None, 5432, 5545])
def test_plain_pytest_requires_owned_receipt_before_any_connection(
    tmp_path: Path, port: int | None
) -> None:
    """Missing configuration and shared ports cannot enter destructive fixtures."""
    if port is not None:
        (tmp_path / ".env.test").write_text(
            f"TEST_DATABASE_URL=postgresql+psycopg://{USER}:{SECRET}"
            f"@127.0.0.1:{port}/mediflow_test\n",
            encoding="utf-8",
        )
    tests = tmp_path / "tests"
    tests.mkdir()
    shutil.copy(BACKEND / "tests/conftest.py", tests / "conftest.py")
    (tests / "test_body.py").write_text(
        "def test_body():\n    raise AssertionError('TEST BODY RAN')\n", encoding="utf-8"
    )
    (tmp_path / "block_connections.py").write_text(
        "from sqlalchemy.engine import Engine\n"
        "def block(*args, **kwargs):\n"
        "    raise AssertionError('DATABASE CONNECTION ATTEMPTED')\n"
        "Engine.connect = block\n",
        encoding="utf-8",
    )
    environment = _isolated_env()
    environment = {k: v for k, v in environment.items() if not k.startswith("PHASE12_")}
    environment["PYTHONPATH"] = str(tmp_path) + os.pathsep + str(BACKEND)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "block_connections",
            "-p",
            "no:cacheprovider",
            "-q",
            str(tests),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert "without an owned ephemeral receipt" in output
    assert "DATABASE CONNECTION ATTEMPTED" not in output
    assert "TEST BODY RAN" not in output
    _assert_no_credentials(output)


def test_alembic_upgrade_is_refused_before_an_engine_exists() -> None:
    probe = (
        "import sqlalchemy\n"
        "def forbidden(*args, **kwargs):\n"
        "    raise SystemExit('ENGINE CREATED')\n"
        "sqlalchemy.engine_from_config = forbidden\n"
        "from alembic.config import main\n"
        "main(argv=['-c', 'alembic.ini', 'upgrade', 'head'])\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=BACKEND,
        env=_isolated_env(DATABASE_URL=LEGACY_TEST_URL, APP_ENV="test"),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "ProtectedDatabaseError" in output
    assert "Refusing to run Alembic migrations" in output
    assert "ENGINE CREATED" not in output
    _assert_no_credentials(output)
