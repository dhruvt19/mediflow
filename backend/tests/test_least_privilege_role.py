"""AUD-039: the provisioned API login can read and write rows - and nothing else."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Generator

import psycopg
import pytest
from psycopg import errors
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from app.core.config import get_settings
from app.db.provision_roles import RoleProvisioner


def _owner_dsn() -> str:
    return get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)


@pytest.fixture
def app_role() -> Generator[tuple[str, str], None, None]:
    """A freshly provisioned role on the test database; dropped afterwards."""

    role = f"mf_app_{uuid.uuid4().hex[:10]}"
    password = secrets.token_urlsafe(24)
    with psycopg.connect(_owner_dsn(), autocommit=True) as owner:
        provisioner = RoleProvisioner(owner)
        report = provisioner.apply(provisioner.plan_for(role), password=password)
        assert report["tables_granted"] > 10
    params = conninfo_to_dict(_owner_dsn())
    params.update(user=role, password=password)
    try:
        yield role, make_conninfo(**params)
    finally:
        with psycopg.connect(_owner_dsn(), autocommit=True) as owner:
            owner.execute(psycopg.sql.SQL("DROP OWNED BY {}").format(psycopg.sql.Identifier(role)))
            owner.execute(psycopg.sql.SQL("DROP ROLE {}").format(psycopg.sql.Identifier(role)))


def _refused(dsn: str, statement: str) -> bool:
    with psycopg.connect(dsn) as connection:
        try:
            connection.execute(statement)
        except errors.InsufficientPrivilege:
            return True
        finally:
            connection.rollback()
    return False


def test_the_role_logs_in_with_its_scram_verifier_and_reads_rows(app_role) -> None:
    role, dsn = app_role
    with psycopg.connect(dsn) as connection:
        assert connection.execute("SELECT current_user").fetchone()[0] == role
        connection.execute("SELECT count(*) FROM users").fetchone()
        flags = connection.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
    assert flags == (False, False, False, False)


def test_the_role_can_write_ordinary_rows(app_role) -> None:
    _role, dsn = app_role
    key = f"priv-{uuid.uuid4().hex}"
    with psycopg.connect(dsn) as connection:
        connection.execute(
            "INSERT INTO idempotency_keys (id, idempotency_key, endpoint, request_fingerprint) "
            "VALUES (%s, %s, 'POST /probe', %s)",
            (uuid.uuid4(), key, "0" * 64),
        )
        connection.execute("DELETE FROM idempotency_keys WHERE idempotency_key = %s", (key,))
        connection.rollback()


@pytest.mark.parametrize(
    "statement",
    [
        "TRUNCATE audit_events",
        "UPDATE audit_events SET action = action",
        "DELETE FROM audit_events",
        "DELETE FROM pre_visit_summaries",
        "ALTER TABLE users ADD COLUMN injected text",
        "DROP TABLE idempotency_keys",
        "CREATE TABLE injected (id int)",
        "CREATE ROLE injected_role",
    ],
)
def test_the_role_cannot_change_schema_or_erase_the_audit_trail(app_role, statement: str) -> None:
    _role, dsn = app_role
    assert _refused(dsn, statement), f"{statement!r} must be refused for the API login"


def test_reprovisioning_is_idempotent_and_rotates_the_password(app_role) -> None:
    role, dsn = app_role
    rotated = secrets.token_urlsafe(24)
    with psycopg.connect(_owner_dsn(), autocommit=True) as owner:
        provisioner = RoleProvisioner(owner)
        provisioner.apply(provisioner.plan_for(role), password=rotated)
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(dsn).close()
    params = conninfo_to_dict(dsn)
    params["password"] = rotated
    with psycopg.connect(make_conninfo(**params)) as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)
