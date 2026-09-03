"""Request-scoped database session dependency."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy.orm import Session

from app.db.session import SessionLocal


def get_db() -> Generator[Session, None, None]:
    """Yield a database session scoped to a single request.

    The session is always closed at the end of the request, even if an
    exception is raised, so connections are never leaked back to the pool
    in a dirty state.
    """

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
