"""Process-scoped LangGraph runtime (spec Sections 9, 10, 53).

Owns the PostgreSQL connection pool and checkpointer, and exposes the one
compiled graph instance for the orchestration service to invoke/resume.

LIFECYCLE: a single ``GraphRuntime`` is created once during FastAPI's
``lifespan`` startup (see ``app.main``) and closed at shutdown — never
created per-request, never a bare module-level global (spec Section 19).
It is reached via ``request.app.state.graph_runtime`` and a thin
dependency (``app.dependencies.orchestration.get_graph_runtime``), never a
mutable global variable.

CHECKPOINTER: startup owns the pool and library schema setup. Orchestration
services use a session-bound runtime: the supported ``PostgresSaver`` connection
constructor receives the request's existing psycopg connection. Checkpoints,
domain records, audit events and replay responses then share one transaction.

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

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from sqlalchemy.orm import Session

from app.core.exceptions import WorkflowExecutionError
from app.core.logging import get_logger
from app.core.observability import observed
from app.db.safety import ensure_unprotected_database
from app.llm.client import create_llm_client
from app.orchestration.contracts import DocumentationService
from app.orchestration.graph import GraphFactory
from app.orchestration.identifiers import thread_config
from app.orchestration.state import DocumentationResult, WorkflowStage, WorkflowState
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
        *,
        session: Session | None = None,
    ) -> None:
        self._pool = connection_pool
        self._graph = graph
        self._documentation_service = documentation_service
        self._session = session

    def for_session(self, session: Session) -> GraphRuntime:
        """Borrow the request transaction without owning its session or pool.

        Resolve its connection at each graph operation, not at construction:
        an idempotency collision can roll back and replace that connection.
        No setup, commit, rollback or connection close belongs to this view.
        """
        return GraphRuntime(self._pool, self._graph, self._documentation_service, session=session)

    def _transaction_graph(self) -> CompiledStateGraph:
        if self._session is None:
            return self._graph
        connection = self._session.connection()
        driver = connection.connection.driver_connection
        if not isinstance(driver, psycopg.Connection) or driver.autocommit:
            raise RuntimeError("Workflow transactions require a non-autocommit psycopg connection")
        # SQLAlchemy's logical begin can precede PostgreSQL's physical BEGIN.
        # Establish the outer transaction before the saver's pipeline fallback
        # enters conn.transaction(), so that fallback can only own a savepoint.
        if driver.info.transaction_status == psycopg.pq.TransactionStatus.IDLE:
            connection.exec_driver_sql("SELECT 1")
        return self._graph.copy(update={"checkpointer": PostgresSaver(driver)})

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

    def database_ready(self, *, timeout: float = 2.0) -> bool:
        """Whether the pool can hand out a working connection within ``timeout``."""

        try:
            with self._pool.connection(timeout=timeout) as connection:
                connection.execute("SELECT 1")
        except (psycopg.Error, PoolTimeout):
            return False
        return True

    def close(self) -> None:
        """Release the connection pool. Called from the application's
        lifespan shutdown hook."""

        if self._session is None:
            self._pool.close()

    @observed("workflow.start")
    def start(self, initial_state: WorkflowState, *, workflow_id: uuid.UUID) -> dict:
        """Run the graph from ``START`` for a brand-new workflow. Executes
        synchronously through every node until the graph either reaches
        ``END`` or pauses at the human-review interrupt."""

        config = thread_config(workflow_id)
        return self._transaction_graph().invoke(initial_state, config)

    @observed("workflow.resume")
    def resume(self, resume_value: str, *, workflow_id: uuid.UUID) -> dict:
        """Resume a workflow paused at the human-review interrupt with the
        reviewer's decision (``"approve"`` or ``"reject"``)."""

        config = thread_config(workflow_id)
        return self._transaction_graph().invoke(Command(resume=resume_value), config)

    @observed("checkpoint.write")
    def update_state(self, values: dict, *, workflow_id: uuid.UUID) -> None:
        """Merge ``values`` into the checkpointed workflow state without
        advancing the clinical workflow. Used to store ``clinical_document_id``
        after persist-on-approve and a regenerated draft without consuming
        the human-review interrupt.
        """

        config = thread_config(workflow_id)
        graph = self._transaction_graph()
        previous = graph.get_state(config)
        graph.update_state(config, values)
        # update_state replaces the interrupted task with a scheduled task.
        # Re-enter only the pure human-review node to persist its new interrupt;
        # otherwise a regenerated draft would appear non-resumable on retry.
        if previous.interrupts and graph.get_state(config).next == (
            WorkflowStage.HUMAN_REVIEW.value,
        ):
            graph.invoke(None, config)

    @observed("workflow.regenerate")
    def regenerate_documentation(self, state: WorkflowState) -> DocumentationResult:
        """Run the Documentation Agent against ``state`` without invoking
        the graph. Callers must not consume the human-review interrupt.
        """

        if self._documentation_service is None:
            raise WorkflowExecutionError("Documentation regeneration is not configured.")
        return self._documentation_service.generate(state)

    @observed("checkpoint.read")
    def get_state(self, *, workflow_id: uuid.UUID) -> StateSnapshot:
        """Read the current persisted state for a workflow without
        advancing execution. Returns a snapshot with empty ``values`` if
        no checkpoint exists yet for this ``workflow_id``."""

        config = thread_config(workflow_id)
        return self._transaction_graph().get_state(config)
