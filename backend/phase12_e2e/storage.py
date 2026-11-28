"""Validate existing storage and preserve pre-existing rows without running DDL."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import dict_row
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

CHECKPOINT_TABLES = (
    "checkpoint_migrations",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
)


def _expected_alembic_head() -> str:
    """The single migration head this code expects (read from alembic/versions).

    A hard-coded revision went stale with every new migration and stopped
    every connected suite. Storage must be at exactly the head of the code
    under test: an older protected database fails closed, as it should.
    """
    from app.db.startup import expected_schema_heads

    heads = expected_schema_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Expected one Alembic head, found {sorted(heads)}")
    return next(iter(heads))


ALEMBIC_HEAD = _expected_alembic_head()


@dataclass(frozen=True)
class StorageConfig:
    """One database, existing public application schema, existing package namespace."""

    database_url: str = field(repr=False)
    checkpoint_schema: str

    def __post_init__(self) -> None:
        url = make_url(self.database_url)
        if (url.host, url.port, url.database) != ("127.0.0.1", 5543, "mediflow_test"):
            raise ValueError("Only 127.0.0.1:5543/mediflow_test is permitted")
        if url.drivername != "postgresql+psycopg":
            raise ValueError("The Phase-12 lifecycle requires postgresql+psycopg")
        if not re.fullmatch(r"phase12_[a-z0-9_]+", self.checkpoint_schema):
            raise ValueError("An explicit existing Phase-12 checkpoint schema is required")

    @property
    def routed_url(self) -> str:
        # Application tables resolve in public; only existing checkpoint tables
        # fall through to the package namespace. setup() is never called here.
        url = make_url(self.database_url).set(
            query={"options": f"-csearch_path=public,{self.checkpoint_schema}"}
        )
        return url.render_as_string(hide_password=False)

    def missing_namespace_probe(self) -> StorageConfig:
        """Retain target guards while probing a namespace that must not exist."""
        return type(self)(self.database_url, "phase12_nonexistent_lifecycle_probe")

    @property
    def dsn(self) -> str:
        return self.routed_url.replace("postgresql+psycopg://", "postgresql://", 1)

    def validate(self) -> None:
        """Read-only fail-closed preflight; missing storage is never initialized."""
        import app.models  # noqa: F401 - metadata inspection only, no schema operations
        from app.db.base import Base

        with psycopg.connect(self.dsn, row_factory=dict_row) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            if connection.execute("SHOW server_version").fetchone()["server_version"] != "16.15":
                raise RuntimeError("Expected PostgreSQL 16.15")
            head = connection.execute("SELECT version_num FROM public.alembic_version").fetchall()
            if head != [{"version_num": ALEMBIC_HEAD}]:
                raise RuntimeError("Unexpected Alembic head")
            for table in Base.metadata.sorted_tables:
                namespace = connection.execute(
                    "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE c.oid=to_regclass(%s)",
                    (table.name,),
                ).fetchone()
                if namespace != {"nspname": "public"}:
                    raise RuntimeError(f"Missing or shadowed application table: {table.name}")
            for table in CHECKPOINT_TABLES:
                namespace = connection.execute(
                    "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE c.oid=to_regclass(%s)",
                    (table,),
                ).fetchone()
                if namespace != {"nspname": self.checkpoint_schema}:
                    raise RuntimeError(f"Missing or shadowed checkpoint table: {table}")
            versions = connection.execute(
                "SELECT v FROM checkpoint_migrations ORDER BY v"
            ).fetchall()
            if [row["v"] for row in versions] != list(range(len(PostgresSaver.MIGRATIONS))):
                raise RuntimeError("Checkpoint migrations do not match the installed package")


@dataclass(frozen=True)
class DatabaseSnapshot:
    """Schema definitions and hashes, never plaintext application payloads."""

    definitions: dict[str, list[dict[str, Any]]]
    rows: dict[str, dict[str, str]]

    @classmethod
    def capture(cls, config: StorageConfig) -> DatabaseSnapshot:
        definitions: dict[str, list[dict[str, Any]]] = {}
        rows: dict[str, dict[str, str]] = {}
        with psycopg.connect(config.dsn, row_factory=dict_row) as connection:
            connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            schemas = "n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname !~ '^pg_'"
            queries = {
                "tables": "SELECT n.nspname,c.relname,c.relkind FROM pg_class c "
                "JOIN pg_namespace n "
                f"ON n.oid=c.relnamespace WHERE {schemas} AND c.relkind IN ('r','p') "
                "ORDER BY 1,2",
                "columns": "SELECT n.nspname,c.relname,a.attname,"
                "format_type(a.atttypid,a.atttypmod) "
                f"AS type,a.attnotnull,pg_get_expr(d.adbin,d.adrelid) AS default_expr "
                "FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace LEFT JOIN pg_attrdef d "
                f"ON d.adrelid=c.oid AND d.adnum=a.attnum WHERE {schemas} "
                "AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped ORDER BY 1,2,3",
                "constraints": "SELECT n.nspname,c.conname,"
                "pg_get_constraintdef(c.oid) AS definition "
                "FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace "
                f"WHERE {schemas} ORDER BY 1,2",
                "indexes": "SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes "
                "WHERE schemaname NOT IN ('pg_catalog','information_schema') ORDER BY 1,2,3",
                "triggers": "SELECT n.nspname,c.relname,t.tgname,"
                "pg_get_triggerdef(t.oid) AS definition "
                "FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n "
                f"ON n.oid=c.relnamespace WHERE {schemas} AND NOT t.tgisinternal ORDER BY 1,2,3",
                "functions": "SELECT n.nspname,p.proname,"
                "pg_get_function_identity_arguments(p.oid) AS arguments,"
                "pg_get_functiondef(p.oid) AS definition FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid=p.pronamespace "
                f"WHERE {schemas} AND p.prokind IN ('f','p') ORDER BY 1,2,3",
            }
            for name, query in queries.items():
                definitions[name] = connection.execute(query).fetchall()
            for table in definitions["tables"]:
                schema, name = table["nspname"], table["relname"]
                keys = connection.execute(
                    "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid=i.indrelid "
                    "AND a.attnum=ANY(i.indkey) WHERE i.indrelid=to_regclass(%s) "
                    "AND i.indisprimary ORDER BY a.attnum",
                    (f"{schema}.{name}",),
                ).fetchall()
                if not keys:
                    raise RuntimeError(
                        f"Cannot preserve rows without primary keys: {schema}.{name}"
                    )
                query = sql.SQL(
                    "SELECT jsonb_build_array({})::text AS key, "
                    "md5(to_jsonb(t)::text) AS digest FROM {} t"
                ).format(
                    sql.SQL(",").join(sql.Identifier(key["attname"]) for key in keys),
                    sql.Identifier(schema, name),
                )
                rows[f"{schema}.{name}"] = {
                    row["key"]: row["digest"] for row in connection.execute(query)
                }
        return cls(definitions, rows)

    def assert_preserved(self, after: DatabaseSnapshot) -> None:
        assert self.definitions == after.definitions, "Database schema changed"
        for table, existing in self.rows.items():
            for key, digest in existing.items():
                assert after.rows[table].get(key) == digest, f"Existing row changed: {table}/{key}"


@dataclass
class OwnedRecords:
    """Explicit PK ownership; never infer ownership from all newly visible rows.

    Audit, checkpoint, and immutable revision history are retained. Foreign-key
    parents required by that history remain too; no trigger is bypassed.
    """

    session_factory: Callable[[], Session]
    baseline: dict[str, set[uuid.UUID]]
    owned: dict[str, set[uuid.UUID]] = field(default_factory=dict)
    retained: dict[str, set[uuid.UUID]] = field(default_factory=dict)

    @classmethod
    def capture(cls, session_factory: Callable[[], Session]) -> OwnedRecords:
        from app.db.base import Base

        with session_factory() as session:
            # Ownership is tracked by UUID ``id``. Tables keyed otherwise (e.g.
            # revoked_access_tokens, keyed by jti) are not cleanup-eligible records.
            baseline = {
                table.name: set(session.scalars(select(table.c.id)))
                for table in Base.metadata.sorted_tables
                if "id" in table.c
            }
        return cls(session_factory, baseline)

    def track(self, table_name: str, record_id: str | uuid.UUID) -> None:
        if table_name not in self.baseline or table_name == "audit_events":
            raise ValueError("Only application records eligible for cleanup may be tracked")
        identifier = uuid.UUID(str(record_id))
        if identifier in self.baseline[table_name]:
            raise ValueError("Cannot claim a pre-existing record")
        self.owned.setdefault(table_name, set()).add(identifier)

    def track_idempotency_key(self, key: str, endpoint: str) -> None:
        from app.models.idempotency_key import IdempotencyKey

        with self.session_factory() as session:
            identifiers = session.scalars(
                select(IdempotencyKey.id).where(
                    IdempotencyKey.idempotency_key == key, IdempotencyKey.endpoint == endpoint
                )
            ).all()
        for identifier in identifiers:
            self.track("idempotency_keys", identifier)

    def cleanup(self) -> None:
        from app.db.base import Base
        from app.models.audit_event import AuditEvent

        with self.session_factory() as session:
            # Immutable generated revisions cannot be deleted. Their existing
            # foreign-key parents must remain too; follow the actual metadata
            # rather than disabling triggers or hardcoding a partial FK list.
            # Full backend regression also produces immutable summaries and
            # proposal decisions. Preserve their parents using the same FK walk.
            retained: dict[str, set[uuid.UUID]] = {
                name: set(session.scalars(select(Base.metadata.tables[name].c.id)))
                for name in ("document_revisions", "pre_visit_summaries", "proposal_decisions")
            }
            retained["users"] = set(
                session.scalars(select(AuditEvent.actor_id).where(AuditEvent.actor_id.is_not(None)))
            )
            changed = True
            while changed:
                changed = False
                for table in Base.metadata.sorted_tables:
                    identifiers = retained.get(table.name, set())
                    if not identifiers:
                        continue
                    for foreign_key in table.foreign_keys:
                        parent = foreign_key.column.table
                        parent_ids = set(
                            session.scalars(
                                select(foreign_key.parent).where(
                                    table.c.id.in_(identifiers), foreign_key.parent.is_not(None)
                                )
                            )
                        )
                        previous = retained.setdefault(parent.name, set())
                        if not parent_ids <= previous:
                            previous.update(parent_ids)
                            changed = True
            self.retained = {
                name: identifiers & self.owned.get(name, set())
                for name, identifiers in retained.items()
                if identifiers & self.owned.get(name, set())
            }
            for table in reversed(Base.metadata.sorted_tables):
                identifiers = self.owned.get(table.name, set()) - retained.get(table.name, set())
                if not identifiers or table.name == "audit_events":
                    continue
                statement = delete(table).where(table.c.id.in_(identifiers))
                if table.name == "users":
                    statement = statement.where(
                        ~select(AuditEvent.id).where(AuditEvent.actor_id == table.c.id).exists()
                    )
                session.execute(statement)
            session.commit()

    def exists(self, table_name: str, identifier: uuid.UUID) -> bool:
        from app.db.base import Base

        with self.session_factory() as session:
            table = Base.metadata.tables[table_name]
            return session.scalar(select(table.c.id).where(table.c.id == identifier)) is not None
