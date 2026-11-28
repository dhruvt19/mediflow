"""Process-scoped LangGraph runtime (spec Sections 9, 10, 53).

Owns the PostgreSQL connection pool and checkpointer, and exposes the one
compiled graph instance for the orchestration service to invoke/resume.

LIFECYCLE: a single ``GraphRuntime`` is created once during FastAPI's
``lifespan`` startup (see ``app.main``) and closed at shutdown — never
created per-request, never a bare module-level global (spec Section 19).
It is reached via ``request.app.state.graph_runtime`` and a thin
dependency (``app.dependencies.orchestration.get_graph_runtime``), never a
mutable global variable.

CHECKPOINTER: startup owns the pool and library schema setup. A session-bound
runtime keeps that same pool checkpointer. Graph nodes read domain rows through
the request session so they see the caller's uncommitted transaction. The
request connection is not shared with the checkpointer: the library's pipeline
cursors leave that connection busy, and a second connection must be able to
read a checkpoint after the request returns.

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
from typing import Any

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command, StateSnapshot
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from sqlalchemy.orm import Session

from app.core.exceptions import WorkflowExecutionError
from app.core.logging import get_logger
from app.core.observability import observed
from app.db.checkpoint_schema import ensure_checkpoint_schema
from app.db.graph_session import bind_graph_session
from app.db.safety import ensure_unprotected_database
from app.llm.client import create_llm_client
from app.orchestration.contracts import DocumentationService
from app.orchestration.graph import CompiledWorkflowGraph, GraphFactory
from app.orchestration.identifiers import thread_config
from app.orchestration.preparation import GenerationPreparer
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
        connection_pool: ConnectionPool[psycopg.Connection[DictRow]],
        graph: CompiledWorkflowGraph,
        documentation_service: DocumentationService | None = None,
        *,
        session: Session | None = None,
        preparer: GenerationPreparer | None = None,
    ) -> None:
        self._pool = connection_pool
        self._graph = graph
        self._documentation_service = documentation_service
        self._session = session
        self._preparer = preparer

    def for_session(self, session: Session) -> GraphRuntime:
        """Bind graph nodes to the request session without owning it or the pool.

        Checkpoints stay on the process pool. Sharing the request connection
        with ``PostgresSaver`` leaves a command in progress, and the next ORM
        read fails. No setup, commit, rollback or connection close belongs
        to this view.
        """
        return GraphRuntime(
            self._pool,
            self._graph,
            self._documentation_service,
            session=session,
            preparer=self._preparer,
        )

    def _transaction_graph(self) -> CompiledWorkflowGraph:
        return self._graph

    @classmethod
    def create(
        cls,
        database_url: str,
        *,
        min_size: int = 1,
        max_size: int = 5,
        knowledge_app_service: KnowledgeRetrievalApplicationService | None = None,
        llm_client: object | None = None,
        allow_checkpoint_setup: bool = True,
    ) -> GraphRuntime:
        """Build the connection pool, verify the checkpoint schema, and
        compile the graph. Intended to be called exactly once per process,
        from the application's lifespan startup hook.

        The checkpoint tables are created by ``python -m
        app.db.setup_checkpoints`` (AUD-047). With ``allow_checkpoint_setup``
        a missing schema is created here instead - development and tests
        only; the API passes ``Settings.checkpoint_setup_allowed``."""

        ensure_unprotected_database(database_url, operation="initialize the LangGraph checkpointer")
        pool: ConnectionPool[psycopg.Connection[DictRow]] = ConnectionPool(
            conninfo=_to_psycopg_dsn(database_url),
            kwargs={"autocommit": True, "row_factory": dict_row},
            min_size=min_size,
            max_size=max_size,
            open=True,
        )
        checkpointer = PostgresSaver(pool)
        ensure_checkpoint_schema(pool, checkpointer, allow_setup=allow_checkpoint_setup)
        client = llm_client or create_llm_client()
        factory = GraphFactory(
            llm_client=client,
            knowledge_app_service=knowledge_app_service,
        )
        graph = factory.build(checkpointer=checkpointer)
        logger.info("GraphRuntime initialized: PostgreSQL checkpointer ready.")
        return cls(pool, graph, factory.documentation_service, preparer=factory.preparer())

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

    @observed("workflow.prepare")
    def prepare_generation(self, state: WorkflowState) -> dict[str, Any]:
        """Run the AI steps for ``state`` with no request session bound (AUD-026).

        Nodes' reads open their own short-lived sessions, so no transaction
        and no lock is held while a model is called. Returns the contexts to
        merge into the state passed to :meth:`start`. A runtime built without
        a preparer returns ``{}`` and the graph computes them as before.
        """

        if self._preparer is None:
            return {}
        with bind_graph_session(None):
            return self._preparer.prepare(state)

    @observed("workflow.start")
    def start(self, initial_state: WorkflowState, *, workflow_id: uuid.UUID) -> dict[str, Any]:
        """Run the graph from ``START`` for a brand-new workflow. Executes
        synchronously through every node until the graph either reaches
        ``END`` or pauses at the human-review interrupt."""

        config = thread_config(workflow_id)
        with bind_graph_session(self._session):
            try:
                result: dict[str, Any] = self._transaction_graph().invoke(initial_state, config)
                return result
            except Exception:
                self._discard_thread(workflow_id)
                raise

    def _discard_thread(self, workflow_id: uuid.UUID) -> None:
        """Remove a thread the pool checkpointer stored before a start failed.

        The pool commits checkpoints on their own. Domain rows still roll
        back with the request. Deleting the new thread keeps those two
        outcomes together when start raises.
        """

        checkpointer = getattr(self._graph, "checkpointer", None)
        delete = getattr(checkpointer, "delete_thread", None)
        if not callable(delete):
            return
        delete(str(workflow_id))

    @observed("workflow.resume")
    def resume(self, resume_value: str, *, workflow_id: uuid.UUID) -> dict[str, Any]:
        """Resume a workflow paused at the human-review interrupt with the
        reviewer's decision (``"approve"`` or ``"reject"``)."""

        config = thread_config(workflow_id)
        with bind_graph_session(self._session):
            result: dict[str, Any] = self._transaction_graph().invoke(
                Command(resume=resume_value), config
            )
            return result

    @observed("checkpoint.write")
    def update_state(self, values: dict[str, Any], *, workflow_id: uuid.UUID) -> None:
        """Merge ``values`` into the checkpointed workflow state without
        advancing the clinical workflow. Used to store ``clinical_document_id``
        after persist-on-approve and a regenerated draft without consuming
        the human-review interrupt.
        """

        config = thread_config(workflow_id)
        with bind_graph_session(self._session):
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
        with bind_graph_session(self._session):
            return self._transaction_graph().get_state(config)
