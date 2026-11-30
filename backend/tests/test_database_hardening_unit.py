"""AUD-039 / AUD-047: role plan, SCRAM, checkpoint check, protected ports, startup refusal."""

from __future__ import annotations

import base64
import hashlib
import hmac
from unittest.mock import MagicMock

import pytest
from psycopg import sql

from app.db import startup
from app.db.checkpoint_schema import (
    EXPECTED_CHECKPOINT_VERSION,
    CheckpointSchemaError,
    ensure_checkpoint_schema,
)
from app.db.provision_roles import (
    APPEND_ONLY_TABLES,
    ProvisioningError,
    RolePlan,
    _validate_role_name,
    scram_sha256_verifier,
)
from app.db.safety import (
    PROTECTED_PORTS_ENV,
    DatabaseTargetError,
    ProtectedDatabaseError,
    ensure_unprotected_database,
    protected_database_ports,
)

PLAN = RolePlan(role="mediflow_app", database="mediflow", schema="public", owner="mediflow")


def _render(statement: sql.Composed) -> str:
    """Render without a connection: identifiers quoted, literals inlined."""

    parts = []
    for part in statement._obj:  # noqa: SLF001 - test-only rendering
        if isinstance(part, sql.Composed):
            parts.append(_render(part))
        elif isinstance(part, sql.SQL):
            parts.append(part._obj)  # noqa: SLF001
        elif isinstance(part, sql.Identifier):
            parts.append(".".join(f'"{name}"' for name in part._obj))  # noqa: SLF001
        elif isinstance(part, sql.Literal):
            parts.append(f"'{part._obj}'")  # noqa: SLF001
    return "".join(parts)


# --- SCRAM verifier -----------------------------------------------------------------


def test_scram_verifier_has_postgres_format_and_verifies_the_password() -> None:
    salt = b"0123456789abcdef"
    verifier = scram_sha256_verifier("correct horse", salt=salt)
    mechanism, rest = verifier.split("$", 1)
    params, keys = rest.split("$")
    iterations, salt_b64 = params.split(":")
    stored_b64, server_b64 = keys.split(":")
    assert mechanism == "SCRAM-SHA-256" and int(iterations) == 4096
    assert base64.b64decode(salt_b64) == salt
    salted = hashlib.pbkdf2_hmac("sha256", b"correct horse", salt, 4096)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    assert base64.b64decode(stored_b64) == hashlib.sha256(client_key).digest()
    assert base64.b64decode(server_b64) == hmac.new(salted, b"Server Key", hashlib.sha256).digest()


def test_scram_verifier_salts_every_call() -> None:
    assert scram_sha256_verifier("same") != scram_sha256_verifier("same")


# --- role plan ----------------------------------------------------------------------


def test_the_plan_never_contains_the_plain_password() -> None:
    rendered = " ; ".join(_render(s) for s in PLAN.statements("Pl41n-Secret-Value"))
    assert "Pl41n-Secret-Value" not in rendered
    assert "PASSWORD 'SCRAM-SHA-256$" in rendered


def test_the_plan_grants_rows_only_and_no_schema_rights() -> None:
    rendered = " ; ".join(_render(s) for s in PLAN.statements("x"))
    assert "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS" in rendered
    assert 'REVOKE CREATE ON SCHEMA "public"' in rendered
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES" in rendered
    assert "REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES" in rendered
    assert "ALTER DEFAULT PRIVILEGES" in rendered
    assert "TRUNCATE ON" not in rendered.replace("REVOKE TRUNCATE", "")


def test_append_only_tables_and_alembic_version_are_restricted_when_present() -> None:
    tables = {*APPEND_ONLY_TABLES, "alembic_version", "patients"}
    rendered = [_render(s) for s in PLAN.restrictions(tables)]
    for table in APPEND_ONLY_TABLES:
        assert any(f'REVOKE UPDATE, DELETE ON "public"."{table}"' in r for r in rendered)
    assert any('"alembic_version"' in r and "REVOKE INSERT, UPDATE, DELETE" in r for r in rendered)
    assert PLAN.restrictions({"patients"}) == []


@pytest.mark.parametrize("name", ["", "1app", "app-role", "app role", "a" * 64, 'x";--'])
def test_unsafe_role_names_are_refused(name: str) -> None:
    with pytest.raises(ProvisioningError):
        _validate_role_name(name)


# --- checkpoint schema (AUD-047) -------------------------------------------------------


def _pool_reporting(version: int | None) -> MagicMock:
    connection = MagicMock()
    exists = version is not None
    connection.execute.side_effect = [
        MagicMock(fetchone=MagicMock(return_value=(exists,))),
        MagicMock(fetchone=MagicMock(return_value=(version,))),
    ]
    pool = MagicMock()
    pool.connection.return_value.__enter__.return_value = connection
    return pool


def test_a_current_checkpoint_schema_needs_no_ddl() -> None:
    checkpointer = MagicMock()
    ensure_checkpoint_schema(
        _pool_reporting(EXPECTED_CHECKPOINT_VERSION), checkpointer, allow_setup=False
    )
    checkpointer.setup.assert_not_called()


@pytest.mark.parametrize("version", [None, EXPECTED_CHECKPOINT_VERSION - 1])
def test_a_missing_or_old_schema_refuses_startup_unless_setup_is_allowed(
    version: int | None,
) -> None:
    checkpointer = MagicMock()
    with pytest.raises(CheckpointSchemaError, match="setup_checkpoints"):
        ensure_checkpoint_schema(_pool_reporting(version), checkpointer, allow_setup=False)
    checkpointer.setup.assert_not_called()

    ensure_checkpoint_schema(_pool_reporting(version), checkpointer, allow_setup=True)
    checkpointer.setup.assert_called_once()


# --- protected ports (AUD-047) -----------------------------------------------------------


def test_protected_ports_default_to_the_evidence_database() -> None:
    assert protected_database_ports({}) == frozenset({5543})


def test_protected_ports_come_from_the_environment() -> None:
    assert protected_database_ports({PROTECTED_PORTS_ENV: "6000, 6001"}) == {6000, 6001}
    assert protected_database_ports({PROTECTED_PORTS_ENV: ""}) == frozenset()
    with pytest.raises(ProtectedDatabaseError):
        ensure_unprotected_database(
            "postgresql://u@127.0.0.1:6000/db",
            operation="test",
            environ={PROTECTED_PORTS_ENV: "6000"},
        )


@pytest.mark.parametrize("raw", ["abc", "70000", "0", "5543;6000"])
def test_a_malformed_port_list_fails_closed(raw: str) -> None:
    with pytest.raises(DatabaseTargetError):
        protected_database_ports({PROTECTED_PORTS_ENV: raw})


# --- startup refuses a privileged role in production (AUD-039) ---------------------------


def _fake_connect(*, privileged: bool):
    def connect(*_args, **_kwargs):
        answers = {
            "SHOW server_version": ("16.4",),
            "SELECT system_identifier::text FROM pg_control_system()": ("1",),
            "SELECT to_regclass('public.alembic_version') IS NOT NULL": (True,),
        }
        connection = MagicMock()

        def execute(query: str, *_a):
            result = MagicMock()
            if "version_num" in query:
                result.__iter__.return_value = iter(
                    [(head,) for head in startup.expected_schema_heads()]
                )
            elif "rolsuper" in query:
                result.fetchone.return_value = (privileged,)
            else:
                result.fetchone.return_value = answers.get(query.strip(), (None,))
            return result

        connection.execute.side_effect = execute
        connection.__enter__.return_value = connection
        return connection

    return connect


@pytest.mark.parametrize("privileged", [True, False])
def test_production_startup_refuses_a_superuser_or_table_owner(
    monkeypatch: pytest.MonkeyPatch, privileged: bool
) -> None:
    monkeypatch.setattr(startup.psycopg, "connect", _fake_connect(privileged=privileged))
    url = "postgresql+psycopg://app@127.0.0.1:6543/mediflow"
    if privileged:
        with pytest.raises(startup.DatabaseStartupError, match="least-privilege"):
            startup.verify_database_at_head(url, require_least_privilege=True)
    else:
        identity = startup.verify_database_at_head(url, require_least_privilege=True)
        assert identity.privileged_role is False


def test_development_startup_only_flags_a_privileged_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(startup.psycopg, "connect", _fake_connect(privileged=True))
    identity = startup.verify_database_at_head(
        "postgresql+psycopg://owner@127.0.0.1:6543/mediflow", require_least_privilege=False
    )
    assert identity.privileged_role is True


# --- schema tools never cross databases (AUD-039 follow-up) -------------------------------

from app.db.safety import schema_change_url  # noqa: E402


def test_schema_tools_use_the_owner_url_for_the_same_database() -> None:
    api = "postgresql+psycopg://mediflow_app:x@127.0.0.1:6100/mediflow"
    owner = "postgresql+psycopg://owner:y@127.0.0.1:6100/mediflow"
    assert schema_change_url(api, owner) == owner
    assert schema_change_url(api, None) == api


@pytest.mark.parametrize(
    "owner",
    [
        "postgresql+psycopg://owner:y@127.0.0.1:6200/mediflow",  # other port
        "postgresql+psycopg://owner:y@127.0.0.1:6100/other_db",  # other database
        "postgresql+psycopg://owner:y@10.0.0.9:6100/mediflow",  # other host
    ],
)
def test_schema_tools_refuse_a_migration_url_for_another_database(owner: str) -> None:
    """A stale .env MIGRATION_DATABASE_URL must never redirect a test run's migrations."""

    api = "postgresql+psycopg://stage2:x@127.0.0.1:6100/mediflow"
    with pytest.raises(DatabaseTargetError, match="different databases"):
        schema_change_url(api, owner)
