"""Alembic environment configuration.

The database URL and target metadata come from the application itself
(``app.core.config.get_settings`` / ``app.db.base.Base.metadata``) rather
than being duplicated in ``alembic.ini`` — ORM models and migration state
must stay synchronized.
"""

from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

# Ensure every model is imported (and therefore registered on
# Base.metadata) before autogenerate inspects it.
import app.models  # noqa: F401
from alembic import context
from app.core.config import get_settings
from app.db.base import Base
from app.db.safety import ensure_unprotected_database, schema_change_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _schema_change_url(*, connect: bool) -> str:
    """The owner URL for the database ``DATABASE_URL`` names (AUD-039).

    Schema changes run with the owner credentials; the API's own login is
    least-privilege and cannot run DDL. Before anything connects, a protected
    target is refused first, so the refusal names the real reason; then a
    ``MIGRATION_DATABASE_URL`` for any other database is refused. ``%`` is
    escaped for the ConfigParser interpolation Alembic applies to options.
    """

    settings = get_settings()
    if connect:
        ensure_unprotected_database(settings.database_url, operation="run Alembic migrations")
    url = schema_change_url(settings.database_url, settings.migration_database_url)
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return url


def run_migrations_offline() -> None:
    """Run migrations without a live DB connection (generates raw SQL)."""

    url = _schema_change_url(connect=False)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations against a live database connection."""

    url = _schema_change_url(connect=True)
    ensure_unprotected_database(url, operation="run Alembic migrations")
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
