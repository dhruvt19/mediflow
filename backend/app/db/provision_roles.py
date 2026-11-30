"""Provision the least-privilege application database login (AUD-039).

The API used to connect as the role that owns every table, so a bug or an
injected query could ``ALTER``, ``DROP`` or ``TRUNCATE`` anything - including
the append-only audit trail. This command, run by an operator with the owner
(migration) credentials, creates a separate login for the API that can only
read and write rows:

* ``LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS``;
* ``CONNECT`` on the database, ``USAGE`` (never ``CREATE``) on the schema;
* ``SELECT, INSERT, UPDATE, DELETE`` on tables and ``USAGE, SELECT`` on
  sequences - no ``TRUNCATE``, ``REFERENCES`` or ``TRIGGER``;
* append-only tables are ``SELECT, INSERT`` only (``UPDATE``/``DELETE``
  revoked, on top of the triggers that already refuse them);
* ``alembic_version`` is read-only: the API checks the schema, never moves it;
* default privileges, so tables created by later migrations get the same
  grants without re-running this.

Idempotent: re-running converges on the same privileges (and rotates the
password when one is supplied). The password is never printed: it is read from
``MEDIFLOW_APP_DB_PASSWORD`` or generated and written to ``--write-secret``.

    python -m app.db.provision_roles --role mediflow_app --write-secret ../secrets/app-db.env
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import hmac
import json
import os
import secrets
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from app.core.config import get_settings
from app.db.safety import ensure_unprotected_database, schema_change_url

#: Tables whose rows must never change once written.
APPEND_ONLY_TABLES: tuple[str, ...] = (
    "audit_events",
    "pre_visit_summaries",
    "proposal_decisions",
)
#: ``document_revisions`` stays UPDATE-able: linking a revision to its
#: finalized document sets ``clinical_document_id`` once (its trigger allows
#: exactly that and nothing else).

_ROLE_NAME_MAX = 63
_SCRAM_ITERATIONS = 4096


def scram_sha256_verifier(password: str, *, salt: bytes | None = None) -> str:
    """The SCRAM-SHA-256 verifier PostgreSQL stores for ``password``.

    Sending the verifier instead of the password means the plain text never
    reaches the server, so it cannot appear in a statement log.
    """

    salt = salt or secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _SCRAM_ITERATIONS)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()

    def b64(value: bytes) -> str:
        return base64.b64encode(value).decode("ascii")

    return f"SCRAM-SHA-256${_SCRAM_ITERATIONS}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


class ProvisioningError(RuntimeError):
    """The role could not be provisioned safely."""


@dataclass(frozen=True, slots=True)
class RolePlan:
    """Everything needed to (re)provision the application role."""

    role: str
    database: str
    schema: str
    owner: str

    def statements(self, password: str) -> list[sql.Composed]:
        role = sql.Identifier(self.role)
        schema = sql.Identifier(self.schema)
        owner = sql.Identifier(self.owner)
        plan: list[sql.Composed] = [
            sql.SQL(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {name}) "
                "THEN CREATE ROLE {role} LOGIN; END IF; END $$"
            ).format(name=sql.Literal(self.role), role=role),
            sql.SQL(
                "ALTER ROLE {role} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS INHERIT CONNECTION LIMIT 50 PASSWORD {password}"
            ).format(role=role, password=sql.Literal(scram_sha256_verifier(password))),
            sql.SQL("GRANT CONNECT ON DATABASE {db} TO {role}").format(
                db=sql.Identifier(self.database), role=role
            ),
            sql.SQL("GRANT USAGE ON SCHEMA {schema} TO {role}").format(schema=schema, role=role),
            sql.SQL("REVOKE CREATE ON SCHEMA {schema} FROM {role}").format(
                schema=schema, role=role
            ),
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role}"
            ).format(schema=schema, role=role),
            sql.SQL(
                "REVOKE TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA {schema} FROM {role}"
            ).format(schema=schema, role=role),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {role}").format(
                schema=schema, role=role
            ),
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
            ).format(owner=owner, schema=schema, role=role),
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {owner} IN SCHEMA {schema} "
                "GRANT USAGE, SELECT ON SEQUENCES TO {role}"
            ).format(owner=owner, schema=schema, role=role),
        ]
        return plan

    def restrictions(self, existing_tables: set[str]) -> list[sql.Composed]:
        role = sql.Identifier(self.role)
        plan: list[sql.Composed] = []
        for table in APPEND_ONLY_TABLES:
            if table in existing_tables:
                plan.append(
                    sql.SQL("REVOKE UPDATE, DELETE ON {schema}.{table} FROM {role}").format(
                        schema=sql.Identifier(self.schema), table=sql.Identifier(table), role=role
                    )
                )
        if "alembic_version" in existing_tables:
            revoke = "REVOKE INSERT, UPDATE, DELETE ON {schema}.{table} FROM {role}"
            plan.append(
                sql.SQL(revoke).format(
                    schema=sql.Identifier(self.schema),
                    table=sql.Identifier("alembic_version"),
                    role=role,
                )
            )
        return plan


def _validate_role_name(role: str) -> str:
    if not role or len(role) > _ROLE_NAME_MAX or not role.replace("_", "").isalnum():
        raise ProvisioningError("Role name must be 1-63 letters, digits or underscores.")
    if not role[0].isalpha():
        raise ProvisioningError("Role name must start with a letter.")
    return role


class RoleProvisioner:
    """Applies a :class:`RolePlan` over an owner connection."""

    def __init__(self, connection: psycopg.Connection) -> None:
        self._connection = connection

    def plan_for(self, role: str) -> RolePlan:
        row = self._connection.execute(
            "SELECT current_database(), current_schema(), current_user"
        ).fetchone()
        assert row is not None  # a SELECT without FROM always returns one row
        database, schema, owner = row
        if role == owner:
            raise ProvisioningError("The application role must not be the owner role.")
        return RolePlan(
            role=_validate_role_name(role), database=database, schema=schema, owner=owner
        )

    def apply(self, plan: RolePlan, *, password: str) -> dict[str, object]:
        tables = {
            row[0]
            for row in self._connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = %s", (plan.schema,)
            )
        }
        with self._connection.transaction():
            for statement in [*plan.statements(password), *plan.restrictions(tables)]:
                self._connection.execute(statement)
        return {
            "role": plan.role,
            "database": plan.database,
            "schema": plan.schema,
            "tables_granted": len(tables),
            "append_only_tables": [t for t in APPEND_ONLY_TABLES if t in tables],
        }


def _write_secret(path: Path, *, role: str, password: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "# Least-privilege API database login (AUD-039). Never commit this file.\n"
        f"MEDIFLOW_APP_DB_ROLE={role}\nMEDIFLOW_APP_DB_PASSWORD={password}\n",
        encoding="utf-8",
    )
    # Owner read/write only; on Windows ACLs are managed separately.
    with contextlib.suppress(OSError):
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--role", default="mediflow_app")
    parser.add_argument(
        "--write-secret",
        type=Path,
        help="write a generated password here (when MEDIFLOW_APP_DB_PASSWORD is not set)",
    )
    args = parser.parse_args(argv)

    password = os.environ.get("MEDIFLOW_APP_DB_PASSWORD")
    generated = password is None
    if password is None:
        if args.write_secret is None:
            raise ProvisioningError("Set MEDIFLOW_APP_DB_PASSWORD or pass --write-secret.")
        password = secrets.token_urlsafe(32)

    settings = get_settings()
    url = schema_change_url(settings.database_url, settings.migration_database_url)
    target = ensure_unprotected_database(url, operation="provision database roles")
    dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(dsn, autocommit=True) as connection:
        provisioner = RoleProvisioner(connection)
        report = provisioner.apply(provisioner.plan_for(args.role), password=password)
    if generated:
        _write_secret(args.write_secret, role=args.role, password=password)
    print(
        json.dumps(
            {
                "event": "database.roles.provisioned",
                "database_target": target.describe(),
                "password": "written to secret file" if generated else "from environment",
                **report,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
