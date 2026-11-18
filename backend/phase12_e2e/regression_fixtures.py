"""Opt-in legacy test fixtures over existing storage; never load legacy lifecycle.

Run only through phase12_e2e.run --suite regression. The ordinary test fixtures
are reused, but schema setup and GraphRuntime.create initialization are replaced.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Generator
from contextlib import ExitStack, asynccontextmanager

import pytest
from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from phase12_e2e.acceptance_storage import configured_storage
from phase12_e2e.fixtures import connected_runtime
from phase12_e2e.storage import OwnedRecords, StorageConfig

# Preserve the validated URL before importing legacy helpers, whose dotenv
# loading otherwise resets it. Importing defines their DDL fixture but does not
# register or execute it: only the explicitly named data fixtures are exported.
_CONFIG = configured_storage(
    os.environ["TEST_DATABASE_URL"], os.environ["PHASE12_CHECKPOINT_SCHEMA"]
)
_ENVIRONMENT = {
    key: os.environ[key]
    for key in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "JWT_SECRET_KEY",
        "APP_ENV",
        "FILE_STORAGE_ROOT",
    )
    if key in os.environ
}

from fastapi import FastAPI  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.llm.fake import FakeLlmClient  # noqa: E402
from app.main import app  # noqa: E402
from app.mcp.runtime import MediFlowMcpRuntime  # noqa: E402
from app.orchestration.runtime import GraphRuntime  # noqa: E402
from app.rag.runtime import RagRuntime  # noqa: E402
from tests import conftest as legacy  # noqa: E402

os.environ.update(_ENVIRONMENT)
os.environ["DATABASE_URL"] = _CONFIG.routed_url
get_settings.cache_clear()
legacy.settings = get_settings()
legacy.test_engine = engine
legacy.TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# Export only data/client fixtures, never the legacy DDL lifecycle.
client = legacy.client
doctor_user = legacy.doctor_user
admin_user = legacy.admin_user
inactive_user = legacy.inactive_user
_clean_test_file_storage = legacy._clean_test_file_storage


@pytest.fixture(scope="session")
def regression_runtime(
    phase12_storage: StorageConfig,
) -> Generator[tuple[GraphRuntime, RagRuntime], None, None]:
    with connected_runtime(phase12_storage, llm_client=FakeLlmClient()) as resources:
        yield resources


@pytest.fixture(scope="session")
def _shared_graph_runtime(
    regression_runtime: tuple[GraphRuntime, RagRuntime],
) -> GraphRuntime:
    return regression_runtime[0]


@pytest.fixture(autouse=True)
def regression_lifespan(
    regression_runtime: tuple[GraphRuntime, RagRuntime],
    phase12_storage: StorageConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None, None, None]:
    runtime, rag = regression_runtime

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.graph_runtime = runtime
        application.state.rag_runtime = rag
        application.state.mcp_runtime = MediFlowMcpRuntime.create(get_settings())
        yield

    with ExitStack() as stack:

        original_create = GraphRuntime.create

        def existing_runtime(database_url: str, **kwargs: object) -> GraphRuntime:
            target = make_url(database_url)
            expected = make_url(phase12_storage.database_url)
            if (target.host, target.port, target.database) == (
                expected.host,
                expected.port,
                expected.database,
            ):
                rebuilt, _ = stack.enter_context(
                    connected_runtime(phase12_storage, llm_client=FakeLlmClient())
                )
                return rebuilt
            # Safety tests call the real constructor with another URL and a
            # mocked pool. Only the acceptance database is redirected.
            return original_create(database_url, **kwargs)

        monkeypatch.setattr(app.router, "lifespan_context", lifespan)
        monkeypatch.setattr(GraphRuntime, "create", staticmethod(existing_runtime))
        yield


@pytest.fixture
def regression_records() -> Generator[OwnedRecords, None, None]:
    """Own inserts from this test, including separately committed graph sessions.

    Real request commits must remain visible to independent checkpoint readers.
    A legacy outer rollback/savepoint would hide MF-04's atomic checkpoints and
    could not establish integration acceptance.
    """
    from app.db.base import Base

    records = OwnedRecords.capture(legacy.TestingSessionLocal)

    def track_flush(session: Session, context: object) -> None:
        bind = session.get_bind()
        bound_engine = getattr(bind, "engine", bind)
        if bound_engine is not engine:
            return
        for instance in session.new:
            table = getattr(instance, "__table__", None)
            identifier = getattr(instance, "id", None)
            if (
                table is not None
                and table.name in Base.metadata.tables
                and identifier is not None
                and table.name != "audit_events"
            ):
                records.track(table.name, identifier)

    event.listen(Session, "after_flush", track_flush)
    try:
        yield records
    finally:
        event.remove(Session, "after_flush", track_flush)
        records.cleanup()


@pytest.fixture
def db_session(regression_records: OwnedRecords) -> Generator[Session, None, None]:
    """A real transaction owner; cleanup is PK-scoped after all borrowers close."""
    with legacy.TestingSessionLocal() as session:
        yield session


@pytest.fixture
def raw_session_factory(
    regression_records: OwnedRecords,
) -> Generator[Callable[[], Session], None, None]:
    sessions: list[Session] = []

    def factory() -> Session:
        session = legacy.TestingSessionLocal()
        sessions.append(session)
        return session

    try:
        yield factory
    finally:
        for session in sessions:
            session.rollback()
            session.close()
