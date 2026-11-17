"""Fail-closed guard that keeps schema-changing workflows off protected PostgreSQL.

Port 5543 is the Phase 12 evidence database (Docker container
``mediflow-phase12-test-pg``). It holds checkpoint schemas that later
acceptance work compares against, so pytest's ``create_all``/``drop_all``
lifecycle, online Alembic migrations, and ``PostgresSaver.setup()`` must never
run against it. The only supported access path is ``python -m phase12_e2e.run``,
which validates that storage read-only and forbids schema operations.

The effective target is resolved with libpq's own connection-string parser,
including query-string ``host``/``port`` overrides and the ``PG*`` environment
fallbacks, so a URL cannot reach the protected port through a form that a naive
URL parse would miss. Nothing here opens a connection.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.core.logging import get_logger

PROTECTED_DATABASE_PORTS: Final[frozenset[int]] = frozenset({5543})

_LIBPQ_DEFAULT_PORT: Final = 5432
_LIBPQ_DEFAULT_HOST: Final = "localhost"
_URL_SCHEME = re.compile(r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*)://")
_POSTGRES_SCHEME = re.compile(r"^postgres(?:ql)?(?:\+[A-Za-z0-9_]+)?$")

logger = get_logger(__name__)


class DatabaseTargetError(ValueError):
    """The database URL is missing, malformed, or cannot be resolved safely."""


class ProtectedDatabaseError(DatabaseTargetError):
    """A schema-changing operation targeted a protected PostgreSQL instance."""


@dataclass(frozen=True)
class DatabaseTarget:
    """Credential-free description of where a connection string would connect."""

    hosts: tuple[str, ...]
    ports: tuple[int, ...]
    database: str | None

    def describe(self) -> str:
        """Render ``host:port/db`` pairs for messages; never includes credentials."""
        if len(self.ports) == 1:
            endpoints = ",".join(f"{host}:{self.ports[0]}" for host in self.hosts)
        else:
            endpoints = ",".join(
                f"{host}:{port}" for host, port in zip(self.hosts, self.ports, strict=False)
            )
        return f"{endpoints}/{self.database or '<default>'}"


def _to_libpq(url: str) -> str:
    match = _URL_SCHEME.match(url)
    if match is None:
        return url  # libpq keyword/value form, e.g. "host=... port=..."
    scheme = match.group("scheme")
    if not _POSTGRES_SCHEME.fullmatch(scheme.lower()):
        raise DatabaseTargetError(
            f"Unsupported database URL scheme {scheme!r}; expected PostgreSQL"
        )
    return "postgresql://" + url[match.end() :]


def _parse_ports(raw: str) -> tuple[int, ...]:
    ports: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            ports.append(_LIBPQ_DEFAULT_PORT)
            continue
        if not item.isdigit():
            raise DatabaseTargetError("Database URL contains a non-numeric port")
        ports.append(int(item))
    return tuple(ports)


def resolve_database_target(
    url: str | None, *, environ: Mapping[str, str] | None = None
) -> DatabaseTarget:
    """Resolve the host(s), port(s) and database libpq would use for ``url``.

    ``environ`` defaults to :data:`os.environ` and supplies libpq's ``PGHOST``,
    ``PGPORT``, ``PGDATABASE`` and ``PGSERVICE`` fallbacks. Error messages never
    contain the URL, because it may carry a password.
    """
    env = os.environ if environ is None else environ
    if url is None or not url.strip():
        raise DatabaseTargetError("No database URL is configured")
    conninfo = _to_libpq(url.strip())
    try:
        params = conninfo_to_dict(conninfo)
    except (psycopg.Error, UnicodeError):
        # libpq's parse errors quote the input, which can include the password.
        raise DatabaseTargetError("Database URL could not be parsed") from None

    if params.get("service") or env.get("PGSERVICE"):
        raise DatabaseTargetError(
            "Database URL uses a pg_service entry whose port cannot be verified; "
            "use an explicit host and port"
        )
    host_value = params.get("host") or params.get("hostaddr")
    host_value = host_value or env.get("PGHOST") or env.get("PGHOSTADDR")
    hosts = tuple(h.strip() or _LIBPQ_DEFAULT_HOST for h in (host_value or "").split(","))
    port_value = params["port"] if "port" in params else env.get("PGPORT", "")
    return DatabaseTarget(
        hosts=hosts,
        ports=_parse_ports(port_value),
        database=params.get("dbname") or env.get("PGDATABASE"),
    )


def ensure_unprotected_database(
    url: str | None, *, operation: str, environ: Mapping[str, str] | None = None
) -> DatabaseTarget:
    """Raise :class:`ProtectedDatabaseError` if ``url`` reaches a protected port.

    Call this immediately before a schema-changing operation, before any
    connection is opened. Returns the resolved target for the caller's logs.
    """
    target = resolve_database_target(url, environ=environ)
    blocked = sorted(PROTECTED_DATABASE_PORTS.intersection(target.ports))
    if blocked:
        logger.error(
            "Refused schema-changing operation on protected PostgreSQL",
            extra={
                "event": "database.guard.refused",
                "operation": operation,
                "outcome": "refused",
            },
        )
        raise ProtectedDatabaseError(
            f"Refusing to {operation}: {target.describe()} uses protected PostgreSQL "
            f"port {', '.join(map(str, blocked))} (Phase 12 evidence database, container "
            "mediflow-phase12-test-pg). Point TEST_DATABASE_URL/DATABASE_URL at a "
            "disposable database, or use `python -m phase12_e2e.run` for the guarded, "
            "read-validated path. See DATABASE_SAFETY_REPORT.md."
        )
    return target
