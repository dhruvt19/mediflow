"""Create or upgrade the LangGraph checkpoint tables (deploy step, AUD-047).

Run with the migration (owner) database URL, next to ``alembic upgrade head``:

    python -m app.db.setup_checkpoints

Uses ``MIGRATION_DATABASE_URL`` when set, otherwise ``DATABASE_URL``. Refuses
protected databases exactly like Alembic does. Prints a one-line JSON result.
"""

from __future__ import annotations

import json
import sys

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from app.core.config import get_settings
from app.db.checkpoint_schema import EXPECTED_CHECKPOINT_VERSION, checkpoint_schema_version
from app.db.safety import ensure_unprotected_database, schema_change_url


def main() -> int:
    settings = get_settings()
    url = schema_change_url(settings.database_url, settings.migration_database_url)
    target = ensure_unprotected_database(url, operation="set up LangGraph checkpoint tables")
    dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
    pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
        conninfo=dsn,
        kwargs={"autocommit": True, "row_factory": dict_row},
        min_size=1,
        max_size=1,
        open=True,
    )
    with pool:
        with pool.connection() as connection:
            before = checkpoint_schema_version(connection)
        PostgresSaver(pool).setup()
        with pool.connection() as connection:
            after = checkpoint_schema_version(connection)
    print(
        json.dumps(
            {
                "event": "checkpoint.schema.setup",
                "database_target": target.describe(),
                "version_before": before,
                "version_after": after,
                "expected": EXPECTED_CHECKPOINT_VERSION,
            }
        )
    )
    return 0 if after == EXPECTED_CHECKPOINT_VERSION else 1


if __name__ == "__main__":
    sys.exit(main())
