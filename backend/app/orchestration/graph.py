"""Composition root for the workflow graph.

    START -> intake -> [failed: END]
                     -> [ok: records_retrieval -> knowledge_retrieval
                          -> documentation -> human_review
                              -> [rejected: END]
                              -> [approved: workflow_action -> END]]

``records_retrieval`` is the real Phase 4 PostgreSQL-backed service.
``knowledge_retrieval`` and ``documentation`` are real Phase 6 LLM agents.
``workflow_action`` stays the Phase 3 mock. Phase 8 does not execute
real actions from this graph.
"""

from __future__ import annotations

from typing import Any, TypeAlias

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.core.config import get_settings
from app.llm.client import create_llm_client
from app.models.enums import ClinicalDocumentType
from app.orchestration import nodes
from app.orchestration.approval_completion import ApprovalCompletionService
from app.orchestration.contracts import (
    DocumentationService,
    KnowledgeRetrievalService,
    RecordsRetrievalService,
    WorkflowActionService,
)
from app.orchestration.preparation import GenerationPreparer
from app.orchestration.state import WorkflowStage, WorkflowState
from app.services.documentation_agent import DocumentationAgent
from app.services.knowledge_retrieval_agent import (
    EmptyKnowledgeRetrievalApplicationService,
    KnowledgeRetrievalAgent,
)
from app.services.knowledge_retrieval_service import KnowledgeRetrievalApplicationService
from app.services.records_retrieval_service import RealRecordsRetrievalService

#: The compiled workflow graph: ``WorkflowState`` in and out, no runtime context.
CompiledWorkflowGraph: TypeAlias = CompiledStateGraph[
    WorkflowState, None, WorkflowState, WorkflowState
]


def default_knowledge_retrieval_service(
    *,
    llm_client: object | None = None,
    knowledge_app_service: KnowledgeRetrievalApplicationService
    | EmptyKnowledgeRetrievalApplicationService
    | None = None,
) -> KnowledgeRetrievalAgent:
    return KnowledgeRetrievalAgent(
        llm_client or create_llm_client(get_settings()),
        knowledge_app_service or EmptyKnowledgeRetrievalApplicationService(),
    )


def default_documentation_service(*, llm_client: object | None = None) -> DocumentationAgent:
    # The prompt requests a SOAP note; the model cannot change the type (AI-19).
    return DocumentationAgent(
        llm_client or create_llm_client(get_settings()),
        required_document_type=ClinicalDocumentType.SOAP_NOTE,
    )


class GraphFactory:
    """Builds and compiles the orchestration graph.

    Phase 6 swaps Knowledge Retrieval and Documentation through the same
    ``Protocol`` seam without changing graph structure, node names, or edges.
    """

    def __init__(
        self,
        *,
        records_retrieval_service: RecordsRetrievalService | None = None,
        knowledge_retrieval_service: KnowledgeRetrievalService | None = None,
        documentation_service: DocumentationService | None = None,
        workflow_action_service: WorkflowActionService | None = None,
        llm_client: object | None = None,
        knowledge_app_service: KnowledgeRetrievalApplicationService
        | EmptyKnowledgeRetrievalApplicationService
        | None = None,
    ) -> None:
        self._records_retrieval_service = records_retrieval_service or RealRecordsRetrievalService()
        client = llm_client
        self._knowledge_retrieval_service = knowledge_retrieval_service or (
            default_knowledge_retrieval_service(
                llm_client=client, knowledge_app_service=knowledge_app_service
            )
        )
        self._documentation_service = documentation_service or default_documentation_service(
            llm_client=client
        )
        # No mock in the production graph (AUD-037): approval completes the
        # workflow; follow-up actions run only through the Workflow Action API.
        self._workflow_action_service = workflow_action_service or ApprovalCompletionService()

    @property
    def documentation_service(self) -> DocumentationService:
        return self._documentation_service

    def preparer(self) -> GenerationPreparer:
        """The AI steps of a new workflow, runnable outside a transaction (AUD-026)."""

        return GenerationPreparer(
            records_retrieval_service=self._records_retrieval_service,
            knowledge_retrieval_service=self._knowledge_retrieval_service,
            documentation_service=self._documentation_service,
        )

    def build(self, *, checkpointer: BaseCheckpointSaver[Any]) -> CompiledWorkflowGraph:
        graph: StateGraph[WorkflowState, None, WorkflowState, WorkflowState] = StateGraph(
            WorkflowState
        )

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
