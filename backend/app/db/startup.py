"""Pre-flight database checks for API startup.

The API never migrates on startup. Before ``PostgresSaver.setup()`` creates its
library tables, startup confirms that the configured database is reachable, is
not protected, and already carries this build's Alembic head. A wrong or
un-migrated database therefore fails startup before any DDL runs against it.

Messages and logs carry only ``host:port/db``, never the URL or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

import psycopg

from alembic.config import Config
from alembic.script import ScriptDirectory
from app.core.logging import get_logger
from app.db.safety import ensure_unprotected_database

_BACKEND_ROOT: Final = Path(__file__).resolve().parents[2]

logger = get_logger(__name__)


class DatabaseStartupError(RuntimeError):
    """Startup refused because the database is unreachable or at the wrong schema."""


@dataclass(frozen=True)
class DatabaseIdentity:
    """Credential-free identity of the database the API is about to use."""

    target: str
    server_version: str
    system_identifier: str | None
    schema_revision: str
    #: The connected role is a superuser or owns the application tables.
    privileged_role: bool = False

    def as_log_extra(self) -> dict[str, str]:
        return {
            "event": "database.startup.verified",
            "operation": "api.startup",
            "outcome": "verified",
            "database_target": self.target,
            "server_version": self.server_version,
            "system_identifier": self.system_identifier or "unavailable",
            "schema_revision": self.schema_revision,
            "privileged_role": str(self.privileged_role).lower(),
        }


def expected_schema_heads() -> frozenset[str]:
    config = Config(str(_BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_ROOT / "alembic"))
    return frozenset(ScriptDirectory.from_config(config).get_heads())


def _system_identifier(connection: psycopg.Connection) -> str | None:
    # pg_control_system() is restricted to privileged roles on some servers.
    try:
        row = connection.execute(
            "SELECT system_identifier::text FROM pg_control_system()"
        ).fetchone()
        assert row is not None  # a scalar SELECT always returns its one row
        identifier: str | None = row[0]
        return identifier
    except psycopg.Error:
        return None


def _log_refusal(target: str, category: str, **extra: str) -> None:
    logger.error(
        "API startup refused by database pre-flight",
        extra={
            "event": "database.startup.refused",
            "operation": "api.startup",
            "outcome": "refused",
            "error_category": category,
            "database_target": target,
            **extra,
        },
    )


_PRIVILEGE_SQL = """
SELECT r.rolsuper OR EXISTS (
    SELECT 1 FROM pg_tables t
    WHERE t.tableowner = current_user AND t.tablename = 'audit_events'
)
FROM pg_roles r WHERE r.rolname = current_user
"""


def verify_database_at_head(
    database_url: str, *, connect_timeout: int = 5, require_least_privilege: bool = False
) -> DatabaseIdentity:
    """Return the database identity, or raise before any schema-changing call.

    With ``require_least_privilege`` (staging/production) startup is refused
    when the API would run as a superuser or as the owner of the application
    tables: it must use the DML-only login from ``app.db.provision_roles``
    (AUD-039). Elsewhere such a role is only logged.
    """

    target = ensure_unprotected_database(database_url, operation="start the API").describe()
    dsn = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(dsn, connect_timeout=connect_timeout, autocommit=True) as connection:
            version_row = connection.execute("SHOW server_version").fetchone()
            assert version_row is not None  # SHOW always returns one row
            server_version = version_row[0]
            system_identifier = _system_identifier(connection)
            table_row = connection.execute(
                "SELECT to_regclass('public.alembic_version') IS NOT NULL"
            ).fetchone()
            assert table_row is not None  # a scalar SELECT always returns its one row
            has_table = table_row[0]
            revisions = (
                {row[0] for row in connection.execute("SELECT version_num FROM alembic_version")}
                if has_table
                else set()
            )
            privileged_row = connection.execute(_PRIVILEGE_SQL).fetchone()
            privileged = bool(privileged_row and privileged_row[0])
    except psycopg.Error:
        _log_refusal(target, "database_unreachable")
        # Driver messages can quote the user name or connection string.
        raise DatabaseStartupError(f"Database {target} is unreachable at startup") from None

    heads = expected_schema_heads()
    if revisions != heads:
        found = ", ".join(sorted(revisions)) or "no Alembic revision"
        _log_refusal(target, "schema_revision_mismatch", schema_revision=found)
        raise DatabaseStartupError(
            f"Database {target} is at {found}; this build expects "
            f"{', '.join(sorted(heads))}. Run `alembic upgrade head` against an approved "
            "database first. The API does not migrate on startup."
        )
    if privileged and require_least_privilege:
        _log_refusal(target, "privileged_database_role")
        raise DatabaseStartupError(
            f"Database {target}: the API is connecting as a superuser or table owner. "
            "Use the least-privilege login created by `python -m app.db.provision_roles` "
            "and keep the owner credentials in MIGRATION_DATABASE_URL."
        )
    if privileged:
        logger.warning(
            "API is using a privileged database role; provision a least-privilege login",
            extra={"event": "database.startup.privileged_role", "database_target": target},
        )
    return DatabaseIdentity(
        target=target,
        server_version=server_version,
        system_identifier=system_identifier,
        schema_revision=",".join(sorted(heads)),
        privileged_role=privileged,
    )
