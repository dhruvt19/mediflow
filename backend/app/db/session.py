"""Database engine and session factory.

There is exactly one :class:`~sqlalchemy.engine.Engine` per process, created
here from the centralized :class:`~app.core.config.Settings`. Everything
else (request-scoped sessions, tests) goes through
:data:`SessionLocal`/:func:`get_db` rather than opening ad hoc connections.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create the SQLAlchemy engine with sensible pooling defaults.

    A dedicated factory function (rather than a bare module-level call) lets
    tests build an isolated engine for a different ``database_url`` without
    monkeypatching module globals.
    """

    url = database_url or get_settings().database_url
    return create_engine(
        url,
        pool_pre_ping=True,  # avoid handing out dead connections after idling
        pool_size=5,
        max_overflow=10,
        future=True,
    )


engine: Engine = create_db_engine()

SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    future=True,
)
