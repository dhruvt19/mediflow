"""Request transaction visible to graph nodes.

The compiled graph is process-scoped and cannot close over one request
session. While a workflow runs on ``GraphRuntime.for_session``, nodes must
still read the caller's open transaction: a second connection cannot see
uncommitted rows. The checkpointer stays on its own pool connection, so
nodes must not open a second session on the request connection either.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session

from app.db.session import SessionLocal

_bound_session: ContextVar[Session | None] = ContextVar("mediflow_graph_session", default=None)


def current_graph_session() -> Session | None:
    """The request session bound for the current workflow operation, if any."""

    return _bound_session.get()


@contextmanager
def bind_graph_session(session: Session | None) -> Iterator[None]:
    """Expose ``session`` to nodes for the duration of one graph operation."""

    if session is None:
        yield
        return
    token = _bound_session.set(session)
    try:
        yield
    finally:
        _bound_session.reset(token)


@contextmanager
def open_graph_session() -> Iterator[Session]:
    """Yield the bound request session, or a short-lived session of our own.

    The bound session is not closed here. The request that owns it commits
    or rolls it back.
    """

    current = _bound_session.get()
    if current is not None:
        yield current
        return
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
