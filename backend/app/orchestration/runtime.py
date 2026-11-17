"""Process-scoped LangGraph runtime (spec Sections 9, 10, 53).

Owns the PostgreSQL connection pool and checkpointer, and exposes the one
compiled graph instance for the orchestration service to invoke/resume.

LIFECYCLE: a single ``GraphRuntime`` is created once during FastAPI's
``lifespan`` startup (see ``app.main``) and closed at shutdown — never
created per-request, never a bare module-level global (spec Section 19).
It is reached via ``request.app.state.graph_runtime`` and a thin
dependency (``app.dependencies.orchestration.get_graph_runtime``), never a
mutable global variable.

CHECKPOINTER: LangGraph's ``PostgresSaver`` manages its own psycopg
connection pool — it does NOT go through the application's SQLAlchemy
``Engine``/``Session`` (spec Section 53: this is not how the library
works). It DOES reuse the same centralized ``DATABASE_URL`` configuration
(spec Sections 9, 37), translated into a plain libpq connection string, so
there is exactly one source of truth for database credentials.

``PostgresSaver.setup()`` performs a one-time, idempotent creation of
LangGraph's own checkpoint tables (``checkpoints``, ``checkpoint_writes``,
``checkpoint_blobs``, ``checkpoint_migrations``). This is NOT managed by
Alembic (spec Section 42) — it is a separate, library-owned schema
lifecycle, invoked once here during application startup. Calling it again
on every startup is safe: it is a idempotent "create if not exists"
operation per the library's own documented behavior.
"""

from __future__ import annotations

import uuid

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.exceptions import WorkflowExecutionError
from app.core.logging import get_logger
from app.db.safety import ensure_unprotected_database
from app.llm.client import create_llm_client
from app.orchestration.contracts import DocumentationService
from app.orchestration.graph import GraphFactory
from app.orchestration.identifiers import thread_config
from app.orchestration.state import DocumentationResult, WorkflowState
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService

logger = get_logger(__name__)


def _to_psycopg_dsn(sqlalchemy_url: str) -> str:
    """Translate MediFlow's SQLAlchemy URL (``postgresql+psycopg://...``)
    into a plain libpq/psycopg connection string, reusing the same
    centralized ``DATABASE_URL`` value (spec Sections 9, 37, 53) rather
    than duplicating credentials in a second setting."""

    return sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)


class GraphRuntime:
    """Application-scoped LangGraph infrastructure: connection pool,
    checkpointer, and the one compiled graph instance for this process."""

    def __init__(
        self,
        connection_pool: ConnectionPool,
        graph: CompiledStateGraph,
        documentation_service: DocumentationService | None = None,
    ) -> None:
        self._pool = connection_pool
        self._graph = graph
        self._documentation_service = documentation_service

    @classmethod
    def create(
        cls,
        database_url: str,
        *,
        min_size: int = 1,
        max_size: int = 5,
        knowledge_app_service: KnowledgeRetrievalApplicationService | None = None,
        llm_client: object | None = None,
    ) -> GraphRuntime:
        """Build the connection pool, run the checkpointer's one-time
        setup, and compile the graph. Intended to be called exactly once
        per process, from the application's lifespan startup hook."""

        ensure_unprotected_database(database_url, operation="initialize the LangGraph checkpointer")
        pool = ConnectionPool(
            conninfo=_to_psycopg_dsn(database_url),
            kwargs={"autocommit": True, "row_factory": dict_row},
            min_size=min_size,
            max_size=max_size,
            open=True,
        )
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        client = llm_client or create_llm_client()
        factory = GraphFactory(
            llm_client=client,
            knowledge_app_service=knowledge_app_service,
        )
        graph = factory.build(checkpointer=checkpointer)
        logger.info("GraphRuntime initialized: PostgreSQL checkpointer ready.")
        return cls(pool, graph, factory.documentation_service)

    def close(self) -> None:
        """Release the connection pool. Called from the application's
        lifespan shutdown hook."""

        self._pool.close()

    def start(self, initial_state: WorkflowState, *, workflow_id: uuid.UUID) -> dict:
        """Run the graph from ``START`` for a brand-new workflow. Executes
        synchronously through every node until the graph either reaches
        ``END`` or pauses at the human-review interrupt."""

        config = thread_config(workflow_id)
        return self._graph.invoke(initial_state, config)

    def resume(self, resume_value: str, *, workflow_id: uuid.UUID) -> dict:
        """Resume a workflow paused at the human-review interrupt with the
        reviewer's decision (``"approve"`` or ``"reject"``)."""

        config = thread_config(workflow_id)
        return self._graph.invoke(Command(resume=resume_value), config)

    def update_state(self, values: dict, *, workflow_id: uuid.UUID) -> None:
        """Merge ``values`` into the checkpointed workflow state without
        advancing the graph. Used to store ``clinical_document_id`` after
        persist-on-approve (LangGraph's transaction is separate from
        SQLAlchemy) and to store a regenerated draft without consuming
        the human-review interrupt.
        """

        config = thread_config(workflow_id)
        self._graph.update_state(config, values)

    def regenerate_documentation(self, state: WorkflowState) -> DocumentationResult:
        """Run the Documentation Agent against ``state`` without invoking
        the graph. Callers must not consume the human-review interrupt.
        """

        if self._documentation_service is None:
            raise WorkflowExecutionError("Documentation regeneration is not configured.")
        return self._documentation_service.generate(state)

    def get_state(self, *, workflow_id: uuid.UUID) -> StateSnapshot:
        """Read the current persisted state for a workflow without
        advancing execution. Returns a snapshot with empty ``values`` if
        no checkpoint exists yet for this ``workflow_id``."""

        config = thread_config(workflow_id)
        return self._graph.get_state(config)
