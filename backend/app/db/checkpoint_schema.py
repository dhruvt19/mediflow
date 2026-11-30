"""LangGraph checkpoint tables: created by an operator job, verified at startup (AUD-047).

``PostgresSaver.setup()`` runs DDL. Running it from API startup meant the API
needed table-creation rights on the database, so it could not run with a
least-privilege role. Now:

* ``python -m app.db.setup_checkpoints`` creates or upgrades the checkpoint
  tables, using the migration (owner) database URL, as a deploy step beside
  ``alembic upgrade head``;
* the API only *checks* that the checkpoint schema is at the version this
  build's LangGraph expects, which needs nothing but ``SELECT``.

Development and test environments may still let startup create the tables
(``checkpoint_auto_setup``), so a fresh local database keeps working.
"""

from __future__ import annotations

from typing import Any, Final

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool

from app.core.logging import get_logger

logger = get_logger(__name__)

#: The checkpoint schema version this build's LangGraph writes (0-based).
EXPECTED_CHECKPOINT_VERSION: Final[int] = len(PostgresSaver.MIGRATIONS) - 1


class CheckpointSchemaError(RuntimeError):
    """The checkpoint tables are missing or older than this build expects."""


def _first(row: object) -> object:
    """First column of a row from either a tuple or a dict row factory."""

    if row is None:
        return None
    if isinstance(row, dict):
        return next(iter(row.values()), None)
    return row[0]  # type: ignore[index]


def checkpoint_schema_version(connection: psycopg.Connection[Any]) -> int | None:
    """The applied checkpoint migration version, or ``None`` before setup."""

    exists = _first(
        connection.execute("SELECT to_regclass('checkpoint_migrations') IS NOT NULL").fetchone()
    )
    if not exists:
        return None
    value = _first(connection.execute("SELECT max(v) FROM checkpoint_migrations").fetchone())
    return None if value is None else int(value)  # type: ignore[call-overload]


def ensure_checkpoint_schema(
    pool: ConnectionPool[psycopg.Connection[Any]], checkpointer: PostgresSaver, *, allow_setup: bool
) -> None:
    """Return when the schema is current; create it only if ``allow_setup``."""

    with pool.connection() as connection:
        version = checkpoint_schema_version(connection)
    if version == EXPECTED_CHECKPOINT_VERSION:
        return
    if allow_setup:
        checkpointer.setup()
        logger.info(
            "LangGraph checkpoint schema created at startup (development/test only)",
            extra={"event": "checkpoint.schema.setup", "outcome": "created"},
        )
        return
    found = "missing" if version is None else f"at version {version}"
    raise CheckpointSchemaError(
        f"The LangGraph checkpoint schema is {found}; this build expects version "
        f"{EXPECTED_CHECKPOINT_VERSION}. Run `python -m app.db.setup_checkpoints` "
        "with the migration database URL first. The API does not run DDL on startup."
    )
