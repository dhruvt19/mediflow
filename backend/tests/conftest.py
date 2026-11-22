"""Shared pytest fixtures.

Tests run against a dedicated, disposable PostgreSQL database (never the
development database) — configured via ``TEST_DATABASE_URL`` in
``.env.test`` (see ``.env.test.example``). Environment variables are set
*before* any ``app`` module is imported so ``Settings`` picks up the test
database from the very first call to :func:`get_settings`.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from collections.abc import Callable, Generator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Operator/CI values already in the process environment win (e.g. a Stage 2
# disposable TEST_DATABASE_URL). .env.test only fills gaps.
load_dotenv(os.path.join(_BACKEND_ROOT, ".env.test"), override=False)

_DEFAULT_TEST_DB_URL = "postgresql+psycopg://offline@127.0.0.1:9/offline"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", _DEFAULT_TEST_DB_URL)
os.environ["APP_ENV"] = "test"
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-do-not-use-in-production")
# Phase 12: patient file attachments must never write into the repository
# working tree during tests. Point the blob store at a disposable directory
# before ``Settings`` is first resolved (see below).
_TEST_FILE_STORAGE_ROOT = os.path.join(
    tempfile.gettempdir(), f"mediflow-test-patient-files-{uuid.uuid4().hex[:8]}"
)
os.environ["FILE_STORAGE_ROOT"] = _TEST_FILE_STORAGE_ROOT

import app.db.session as app_db_session  # noqa: E402
import app.orchestration.nodes as orchestration_nodes  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.safety import DatabaseTargetError, ensure_unprotected_database  # noqa: E402
from app.dependencies.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.mcp.runtime import MediFlowMcpRuntime  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.user import User  # noqa: E402
from app.orchestration.runtime import GraphRuntime  # noqa: E402
from app.security.jwt import create_access_token  # noqa: E402
from app.security.password import hash_password  # noqa: E402

get_settings.cache_clear()
settings = get_settings()

test_engine = create_engine(settings.database_url, future=True)
TestingSessionLocal = sessionmaker(
    bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False, future=True
)

_SCHEMA_LIFECYCLE = "run the pytest create_all/drop_all schema lifecycle"


def _require_disposable_schema_target() -> None:
    """Require receipt-bound ownership before legacy fixtures can mutate storage."""
    target = ensure_unprotected_database(settings.database_url, operation=_SCHEMA_LIFECYCLE)
    receipt = os.environ.get("PHASE12_EPHEMERAL_RECEIPT")
    schema = os.environ.get("PHASE12_CHECKPOINT_SCHEMA")
    if not receipt or not schema:
        raise DatabaseTargetError(
            "Refusing the pytest schema lifecycle without an owned ephemeral receipt. "
            "Use python -m phase12_e2e.ephemeral_environment, or run provider-free "
            "tests through python run_offline_tests.py."
        )
    from phase12_e2e.ephemeral_storage import EphemeralStorageConfig

    config = EphemeralStorageConfig(settings.database_url, schema, Path(receipt))
    expected_port = config.receipt()["port"]
    if (target.hosts, target.ports, target.database) != (
        ("127.0.0.1",),
        (expected_port,),
        "mediflow_stage2_test",
    ):
        raise DatabaseTargetError("Effective pytest connection target differs from its receipt")
    config.validate_cluster_identity()


def pytest_configure() -> None:
    """Abort the session before collection if the schema lifecycle below would
    hit protected storage. A hook rather than an import-time check, because
    ``phase12_e2e.regression_fixtures`` imports this module on that storage
    without registering its DDL fixtures."""

    try:
        _require_disposable_schema_target()
    except DatabaseTargetError as exc:
        raise pytest.UsageError(str(exc)) from None


@pytest.fixture(scope="session", autouse=True)
def _apply_schema() -> Generator[None, None, None]:
    """Create the schema once for the whole test session (equivalent to
    ``alembic upgrade head`` against the isolated test database) and drop
    it afterwards so the test database is left clean."""

    _require_disposable_schema_target()
    Base.metadata.create_all(bind=test_engine)
    yield
    # A leaked savepoint connection blocks DROP TABLE until the client dies.
    # This database is the disposable pytest target, so close every other
    # backend on it before the schema teardown.
    from sqlalchemy import text

    _require_disposable_schema_target()
    test_engine.dispose()
    app_db_session.engine.dispose()
    with test_engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
        )
        conn.commit()
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def _clean_test_file_storage() -> Generator[None, None, None]:
    """Remove the disposable blob-store directory at the end of the session.

    The schema-wide ``drop_all`` cannot do this: the bytes live outside the
    database, so nothing else would ever remove them.
    """

    yield
    shutil.rmtree(_TEST_FILE_STORAGE_ROOT, ignore_errors=True)


@pytest.fixture(scope="session")
def _shared_graph_runtime(_apply_schema: None) -> Generator[GraphRuntime, None, None]:
    """One real ``GraphRuntime`` (PostgreSQL connection pool + compiled
    LangGraph, backed by the same disposable ``mediflow_test`` database)
    shared across the whole test session.

    Rationale (Phase 3 spec Section 30 — "document how tests isolate
    workflow/checkpoint data"): building a brand-new
    ``psycopg_pool.ConnectionPool`` and running
    ``PostgresSaver.setup()`` on every single test's ``TestClient``
    lifespan (see ``_use_shared_graph_runtime`` below) would multiply the
    whole suite's runtime for no isolation benefit — thread ids are
    derived deterministically from each test's own freshly-generated
    ``uuid4()`` encounter id (see ``app.orchestration.identifiers``), so
    tests never collide on the same LangGraph thread regardless of how
    many share this one runtime/connection pool.

    The one test that genuinely needs a *second*, independently
    constructed ``GraphRuntime`` — proving real process-restart
    durability, not just "the same Python object is still resident in
    memory" — builds its own via ``GraphRuntime.create(...)`` directly;
    see ``tests/test_orchestration_durability.py``.
    """

    # Depend on ``_apply_schema`` so this pool closes before ``drop_all``.
    # An open checkpoint connection leaves ``DROP TABLE`` waiting forever.
    del _apply_schema
    runtime = GraphRuntime.create(settings.database_url, min_size=1, max_size=3)
    yield runtime
    runtime.close()


@pytest.fixture(autouse=True)
def _use_shared_graph_runtime(
    _shared_graph_runtime: GraphRuntime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Make every ``TestClient`` in this session reuse
    ``_shared_graph_runtime`` instead of the real application lifespan
    building a brand-new one on every single test."""

    @asynccontextmanager
    async def _fast_test_lifespan(fastapi_app):  # noqa: ANN001 - FastAPI app
        fastapi_app.state.graph_runtime = _shared_graph_runtime
        fastapi_app.state.mcp_runtime = MediFlowMcpRuntime.create(get_settings())
        yield

    monkeypatch.setattr(app.router, "lifespan_context", _fast_test_lifespan)


@pytest.fixture
def db_session(monkeypatch: pytest.MonkeyPatch) -> Generator[Session, None, None]:
    """A session bound to a SAVEPOINT-backed transaction.

    Application code (e.g. ``AuthService``) is free to call ``commit()``
    internally — a new SAVEPOINT is opened after every commit so the outer
    transaction is only ever rolled back, never actually persisted. This is
    what keeps every test isolated and repeatable regardless of how many
    times the code under test commits.

    ``app.orchestration.nodes`` intentionally opens its OWN short-lived
    ``SessionLocal()`` (spec Section 36: the compiled LangGraph graph is
    process-scoped infrastructure and cannot close over a single
    request-scoped ``Session``). In production this is fine — every real
    API request commits normally through ``get_db()``. But in this test
    harness, everything the ``client`` fixture writes lives inside this
    SAVEPOINT-backed transaction and is only ever rolled back, never
    actually committed — so a *second*, independent connection (which is
    exactly what ``app.db.session.engine`` would open) would never see it.
    We therefore monkeypatch the ``SessionLocal`` name that
    ``app.orchestration.nodes`` already imported to a sessionmaker bound
    to this SAME connection/transaction for the duration of the test, so
    orchestration nodes observe the same in-transaction data the test
    just created — without weakening the node's "open its own session"
    production design.
    """

    connection = test_engine.connect()
    outer_transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    nested = connection.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess: Session, transaction) -> None:  # noqa: ANN001
        nonlocal nested
        if not nested.is_active:
            nested = connection.begin_nested()

    shared_session_local = sessionmaker(
        bind=connection, autocommit=False, autoflush=False, expire_on_commit=False, future=True
    )
    # Intake reads the request session while a workflow is bound. This patch
    # remains for any node path that still opens SessionLocal directly.
    if hasattr(orchestration_nodes, "SessionLocal"):
        monkeypatch.setattr(orchestration_nodes, "SessionLocal", shared_session_local)
    # Phase 4 Records Retrieval opens SessionLocal at call time via
    # ``app.db.session`` (same reason as intake_node: the compiled graph
    # cannot close over a request-scoped Session). Patch the factory the
    # real service looks up so retrieval sees this test's SAVEPOINT.
    monkeypatch.setattr(app_db_session, "SessionLocal", shared_session_local)

    try:
        yield session
    finally:
        session.close()
        outer_transaction.rollback()
        connection.close()


@pytest.fixture
def raw_session_factory() -> Generator[Callable[[], Session], None, None]:
    """Factory for brand-new sessions, each bound to its own fresh
    connection, that really COMMIT to the test database — unlike
    ``db_session``/``client``, which share one connection wrapped in an
    outer transaction that is only ever rolled back at teardown.

    Needed for concurrency tests (Phase 2 spec Section 25): a single
    ``Session``/connection cannot exhibit real row-locking contention with
    itself, so any test that needs two genuinely independent database
    transactions racing against the same committed row(s) must use this
    instead of the shared ``db_session`` fixture. Callers are responsible
    for any cleanup of rows they commit, since these are real, durable
    writes for the remainder of the test session (the schema-wide
    ``Base.metadata.drop_all`` in ``_apply_schema`` cleans up at the very
    end regardless).
    """

    sessions: list[Session] = []

    def _factory() -> Session:
        session = TestingSessionLocal()
        sessions.append(session)
        return session

    yield _factory

    for session in sessions:
        session.rollback()
        session.close()


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """A TestClient whose ``get_db`` dependency is overridden to use the
    same rolled-back-at-teardown session as ``db_session``."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def _make_user(
    db_session: Session,
    *,
    email: str,
    password: str,
    role: UserRole,
    full_name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        role=role,
        is_active=is_active,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


# A fixed, known password used across fixtures so tests can log in with it.
TEST_PASSWORD = "StrongPassw0rd!"  # noqa: S105 - test fixture credential, not a real secret


@pytest.fixture
def doctor_user(db_session: Session) -> User:
    unique = uuid.uuid4().hex[:8]
    return _make_user(
        db_session,
        email=f"doctor.{unique}@mediflow.example.com",
        password=TEST_PASSWORD,
        role=UserRole.DOCTOR,
        full_name="Dr. Test Doctor",
    )


@pytest.fixture
def admin_user(db_session: Session) -> User:
    unique = uuid.uuid4().hex[:8]
    return _make_user(
        db_session,
        email=f"admin.{unique}@mediflow.example.com",
        password=TEST_PASSWORD,
        role=UserRole.ADMIN,
        full_name="Test Administrator",
    )


@pytest.fixture
def inactive_user(db_session: Session) -> User:
    unique = uuid.uuid4().hex[:8]
    return _make_user(
        db_session,
        email=f"inactive.{unique}@mediflow.example.com",
        password=TEST_PASSWORD,
        role=UserRole.DOCTOR,
        full_name="Inactive Doctor",
        is_active=False,
    )


def auth_header(user: User) -> dict[str, str]:
    """Build an ``Authorization`` header with a valid access token for the
    given user, for tests that need a pre-authenticated request."""

    token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    return {"Authorization": f"Bearer {token}"}
