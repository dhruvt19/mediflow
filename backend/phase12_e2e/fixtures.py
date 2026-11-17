"""Explicit plugin: no legacy conftest, no schema setup, no shared transaction."""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from phase12_e2e.acceptance_storage import configured_storage
from phase12_e2e.storage import DatabaseSnapshot, OwnedRecords, StorageConfig

if TYPE_CHECKING:
    from app.llm.client import LlmClient
    from app.orchestration.runtime import GraphRuntime
    from app.rag.runtime import RagRuntime


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """Record failing test names promptly without parameter values or payloads."""
    directory = os.environ.get("PHASE12_EVIDENCE_DIR")
    if not report.failed or not directory:
        return
    event = {"test": report.nodeid.split("[", 1)[0], "phase": report.when}
    with (Path(directory) / "live-failures.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")


@pytest.fixture(scope="session")
def phase12_storage() -> Generator[StorageConfig, None, None]:
    config = configured_storage(
        os.environ["TEST_DATABASE_URL"], os.environ["PHASE12_CHECKPOINT_SCHEMA"]
    )
    config.validate()
    before = DatabaseSnapshot.capture(config)
    try:
        yield config
    finally:
        after = DatabaseSnapshot.capture(config)
        config.validate()
        output = Path(os.environ["PHASE12_EVIDENCE_DIR"])
        output.mkdir(parents=True, exist_ok=True)
        report = {"before": asdict(before), "after": asdict(after)}
        (output / "database-invariants.json").write_text(json.dumps(report, indent=2))
        before.assert_preserved(after)


@pytest.fixture(autouse=True)
def phase12_schema_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail if any selected test accidentally invokes an initialization route."""
    from app.db.base import Base

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Schema initialization/destruction is forbidden in Phase-12 E2E")

    monkeypatch.setattr(Base.metadata, "create_all", forbidden)
    monkeypatch.setattr(Base.metadata, "drop_all", forbidden)
    monkeypatch.setattr(PostgresSaver, "setup", forbidden)


@pytest.fixture(autouse=True)
def phase12_external_transport_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep real HTTP traffic local; mock/ASGI transports remain usable in unit tests."""
    import httpx

    original = httpx.HTTPTransport.handle_request
    original_async = httpx.AsyncHTTPTransport.handle_async_request

    def guarded(self, request):
        if request.url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise AssertionError("External HTTP transport is forbidden during guarded acceptance")
        return original(self, request)

    async def guarded_async(self, request):
        if request.url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise AssertionError("External HTTP transport is forbidden during guarded acceptance")
        return await original_async(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", guarded)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", guarded_async)


@pytest.fixture
def phase12_saver(phase12_storage: StorageConfig) -> Generator[PostgresSaver, None, None]:
    # from_conn_string() is package-supported and does not call setup().
    with PostgresSaver.from_conn_string(phase12_storage.dsn) as saver:
        yield saver


@contextmanager
def connected_runtime(
    config: StorageConfig,
    *,
    llm_client: LlmClient | None = None,
) -> Generator[tuple[GraphRuntime, RagRuntime], None, None]:
    """Build real production graph/services using validated, initialized storage.

    Kept callable rather than process-global so a later restart test can construct
    fresh resources. It does not execute any node or call an LLM.
    """
    from app.core.config import get_settings
    from app.llm.client import create_llm_client
    from app.orchestration.graph import GraphFactory
    from app.orchestration.runtime import GraphRuntime
    from app.rag.runtime import RagRuntime
    from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService

    config.validate()
    settings = get_settings()
    if not settings.is_test or settings.database_url != config.routed_url:
        raise RuntimeError("Connected fixture requires the validated test-only configuration")
    rag = RagRuntime.create(settings)
    try:
        with ConnectionPool(
            conninfo=config.dsn,
            min_size=1,
            max_size=3,
            kwargs={"autocommit": True, "row_factory": dict_row},
        ) as pool:
            saver = PostgresSaver(pool)
            factory = GraphFactory(
                llm_client=llm_client or create_llm_client(settings),
                knowledge_app_service=KnowledgeRetrievalApplicationService(rag),
            )
            runtime = GraphRuntime(
                pool, factory.build(checkpointer=saver), factory.documentation_service
            )
            yield runtime, rag
    finally:
        rag.close()


@pytest.fixture
def phase12_records(phase12_storage: StorageConfig) -> Generator[OwnedRecords, None, None]:
    import app.models  # noqa: F401 - register metadata for ordered, PK-scoped cleanup
    from app.db.session import SessionLocal

    records = OwnedRecords.capture(SessionLocal)
    try:
        yield records
    finally:
        records.cleanup()


@pytest.fixture
def phase12_client(
    phase12_storage: StorageConfig, phase12_records: OwnedRecords
) -> Generator[TestClient, None, None]:
    from app.core.config import get_settings
    from app.main import create_app
    from app.mcp.runtime import MediFlowMcpRuntime

    @asynccontextmanager
    async def existing_storage_lifespan(application: FastAPI):
        with connected_runtime(phase12_storage) as (runtime, rag):
            application.state.graph_runtime = runtime
            application.state.rag_runtime = rag
            application.state.mcp_runtime = MediFlowMcpRuntime.create(get_settings())
            yield

    application = create_app()
    # Test-owned app, real route dependencies/sessions; only storage lifecycle
    # differs from normal startup, which initializes package schema.
    application.router.lifespan_context = existing_storage_lifespan
    with TestClient(application) as client:
        yield client
