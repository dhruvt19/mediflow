"""Provision the read-only PostgreSQL login used by the backup service (AUD-038).

The backup job needs to read every row and every catalog entry, and nothing
else. It therefore gets its own login instead of borrowing the owner (which can
run DDL) or the API login (which can write rows):

* ``LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS``;
* membership of the predefined ``pg_read_all_data`` role (PostgreSQL 14+),
  which grants ``SELECT`` on all tables, views and sequences and ``USAGE`` on
  all schemas - including tables created by later migrations;
* ``default_transaction_read_only = on`` as a second guard;
* ``CONNECT`` on the application database only, and a small connection limit.

Run it with the owner login, after ``alembic upgrade head`` (``migrate.sh`` does
this on every deploy). It is idempotent and rotates the password to the value
of ``MEDIFLOW_BACKUP_DB_PASSWORD``. The password is sent as a SCRAM verifier,
so the plain text never reaches the server or its statement log, and it is
never printed.

    python provision_backup_role.py --role mediflow_backup
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass

import psycopg
from psycopg import sql

from app.core.config import get_settings
from app.db.provision_roles import ProvisioningError, scram_sha256_verifier
from app.db.safety import ensure_unprotected_database, schema_change_url

PASSWORD_ENV = "MEDIFLOW_BACKUP_DB_PASSWORD"  # noqa: S105 - a variable name
_ROLE_NAME_MAX = 63
_MINIMUM_PASSWORD_LENGTH = 24
_CONNECTION_LIMIT = 5


def validate_role_name(role: str) -> str:
    """Accept only plain identifiers, so the name is safe in any log line."""

    if not role or len(role) > _ROLE_NAME_MAX or not role.replace("_", "").isalnum():
        raise ProvisioningError("Role name must be 1-63 letters, digits or underscores.")
    if not role[0].isalpha():
        raise ProvisioningError("Role name must start with a letter.")
    return role


@dataclass(frozen=True, slots=True)
class BackupRolePlan:
    """The statements that converge the backup login on its privileges."""

    role: str
    database: str

    def statements(self, password: str) -> list[sql.Composed]:
        role = sql.Identifier(self.role)
        return [
            sql.SQL(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {name}) "
                "THEN CREATE ROLE {role} LOGIN; END IF; END $$"
            ).format(name=sql.Literal(self.role), role=role),
            sql.SQL(
                "ALTER ROLE {role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS INHERIT CONNECTION LIMIT {limit} "
                "PASSWORD {password}"
            ).format(
                role=role,
                limit=sql.Literal(_CONNECTION_LIMIT),
                password=sql.Literal(scram_sha256_verifier(password)),
            ),
            # INHERIT (above) is required: pg_dump uses the membership's
            # privileges without an explicit SET ROLE.
            sql.SQL("GRANT pg_read_all_data TO {role}").format(role=role),
            sql.SQL("ALTER ROLE {role} SET default_transaction_read_only = on").format(role=role),
            sql.SQL("REVOKE ALL ON DATABASE {db} FROM {role}").format(
                db=sql.Identifier(self.database), role=role
            ),
            sql.SQL("GRANT CONNECT ON DATABASE {db} TO {role}").format(
                db=sql.Identifier(self.database), role=role
            ),
        ]


class BackupRoleProvisioner:
    """Applies a :class:`BackupRolePlan` over an owner connection."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def plan_for(self, role: str) -> BackupRolePlan:
        row = self._connection.execute("SELECT current_database(), current_user").fetchone()
        if row is None:
            raise ProvisioningError("Could not read the current database and user.")
        database, owner = row
        if role == owner:
            raise ProvisioningError("The backup role must not be the owner role.")
        return BackupRolePlan(role=validate_role_name(role), database=database)

    def apply(self, plan: BackupRolePlan, *, password: str) -> dict[str, object]:
        with self._connection.transaction():
            for statement in plan.statements(password):
                self._connection.execute(statement)
        member = self._connection.execute(
            "SELECT pg_has_role(%s, 'pg_read_all_data', 'USAGE')", (plan.role,)
        ).fetchone()
        return {
            "role": plan.role,
            "database": plan.database,
            "reads_all_data": bool(member and member[0]),
        }


def read_password(environ: dict[str, str]) -> str:
    password = environ.get(PASSWORD_ENV, "")
    if len(password) < _MINIMUM_PASSWORD_LENGTH or password != password.strip():
        raise ProvisioningError(
            f"{PASSWORD_ENV} must be set to a generated secret of at least "
            f"{_MINIMUM_PASSWORD_LENGTH} characters."
        )
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--role", default="mediflow_backup")
    args = parser.parse_args(argv)

    password = read_password(dict(os.environ))
    settings = get_settings()
    url = schema_change_url(settings.database_url, settings.migration_database_url)
    target = ensure_unprotected_database(url, operation="provision the backup role")
    dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, autocommit=True) as connection:
        provisioner = BackupRoleProvisioner(connection)
        report = provisioner.apply(provisioner.plan_for(args.role), password=password)
    print(
        json.dumps(
            {
                "event": "database.backup_role.provisioned",
                "database_target": target.describe(),
                **report,
            }
        )
    )
    return 0 if report["reads_all_data"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ProvisioningError as exc:
        print(json.dumps({"event": "database.backup_role.failed", "reason": str(exc)}))
        sys.exit(2)
