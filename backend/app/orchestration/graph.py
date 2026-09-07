"""Composition root for the Phase 3 workflow graph (spec Section 17: one
clear place graphs get built — never scattered across the codebase).

    START -> intake -> [failed: END]
                     -> [ok: records_retrieval -> knowledge_retrieval
                          -> documentation -> human_review
                              -> [rejected: END]
                              -> [approved: workflow_action -> END]]

``records_retrieval`` is the real Phase 4 PostgreSQL-backed service.
``knowledge_retrieval``, ``documentation``, and ``workflow_action`` remain
deterministic mocks — see ``app.orchestration.mocks``.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.orchestration import nodes
from app.orchestration.contracts import (
    DocumentationService,
    KnowledgeRetrievalService,
    RecordsRetrievalService,
    WorkflowActionService,
)
from app.orchestration.mocks import (
    MockDocumentationService,
    MockKnowledgeRetrievalService,
    MockWorkflowActionService,
)
from app.orchestration.state import WorkflowStage, WorkflowState
from app.services.records_retrieval_service import RealRecordsRetrievalService


class GraphFactory:
    """Builds and compiles the orchestration graph.

    Phase 4 swaps only the Records Retrieval implementation. Later phases
    replace the remaining mock services through the same ``Protocol``
    seam without changing graph structure, node names, or edges.
    """

    def __init__(
        self,
        *,
        records_retrieval_service: RecordsRetrievalService | None = None,
        knowledge_retrieval_service: KnowledgeRetrievalService | None = None,
        documentation_service: DocumentationService | None = None,
        workflow_action_service: WorkflowActionService | None = None,
    ) -> None:
        self._records_retrieval_service = records_retrieval_service or RealRecordsRetrievalService()
        self._knowledge_retrieval_service = (
            knowledge_retrieval_service or MockKnowledgeRetrievalService()
        )
        self._documentation_service = documentation_service or MockDocumentationService()
        self._workflow_action_service = workflow_action_service or MockWorkflowActionService()

    def build(self, *, checkpointer) -> CompiledStateGraph:  # noqa: ANN001 - BaseCheckpointSaver
        graph: StateGraph = StateGraph(WorkflowState)

        graph.add_node(WorkflowStage.INTAKE.value, nodes.intake_node)
        graph.add_node(
            WorkflowStage.RECORDS_RETRIEVAL.value,
            nodes.build_records_retrieval_node(self._records_retrieval_service),
        )
        graph.add_node(
            WorkflowStage.KNOWLEDGE_RETRIEVAL.value,
            nodes.build_knowledge_retrieval_node(self._knowledge_retrieval_service),
        )
        graph.add_node(
            WorkflowStage.DOCUMENTATION.value,
            nodes.build_documentation_node(self._documentation_service),
        )
        graph.add_node(WorkflowStage.HUMAN_REVIEW.value, nodes.human_review_node)
        graph.add_node(
            WorkflowStage.WORKFLOW_ACTION.value,
            nodes.build_workflow_action_node(self._workflow_action_service),
        )

        graph.add_edge(START, WorkflowStage.INTAKE.value)
        graph.add_conditional_edges(
            WorkflowStage.INTAKE.value,
            nodes.route_after_intake,
            {"ok": WorkflowStage.RECORDS_RETRIEVAL.value, "failed": END},
        )
        graph.add_edge(
            WorkflowStage.RECORDS_RETRIEVAL.value, WorkflowStage.KNOWLEDGE_RETRIEVAL.value
        )
        graph.add_edge(WorkflowStage.KNOWLEDGE_RETRIEVAL.value, WorkflowStage.DOCUMENTATION.value)
        graph.add_edge(WorkflowStage.DOCUMENTATION.value, WorkflowStage.HUMAN_REVIEW.value)
        graph.add_conditional_edges(
            WorkflowStage.HUMAN_REVIEW.value,
            nodes.route_after_human_review,
            {"approved": WorkflowStage.WORKFLOW_ACTION.value, "rejected": END},
        )
        graph.add_edge(WorkflowStage.WORKFLOW_ACTION.value, END)

        return graph.compile(checkpointer=checkpointer)
