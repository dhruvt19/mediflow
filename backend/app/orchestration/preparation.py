"""Run a workflow's AI steps before any database transaction opens (AUD-026).

A workflow's generation (records retrieval, knowledge search with model query
planning, and the documentation draft) takes seconds to minutes. It used to
run inside ``graph.invoke`` while the request held an open transaction and the
workflow's advisory lock, so a slow provider kept database locks and a pooled
connection busy for the whole call.

The orchestration service now prepares these outputs first, with only
short-lived read sessions and no lock, then opens the short request
transaction in which the graph runs with the prepared outputs: the nodes find
their result already in the state and do not call a model again. The graph's
structure, checkpoints and audit trail are unchanged.
"""

from __future__ import annotations

from typing import Any

from app.orchestration.state import WorkflowState

#: State keys produced by preparation, in the order the graph's nodes produce them.
PREPARED_KEYS: tuple[str, ...] = ("records_context", "knowledge_context", "documentation_context")


class GenerationPreparer:
    """Runs the same three services the graph's nodes use, in the same order."""

    def __init__(
        self,
        *,
        records_retrieval_service: Any,
        knowledge_retrieval_service: Any,
        documentation_service: Any,
    ) -> None:
        self._records = records_retrieval_service
        self._knowledge = knowledge_retrieval_service
        self._documentation = documentation_service

    def prepare(self, state: WorkflowState) -> dict[str, Any]:
        """Return the prepared contexts to merge into the workflow's initial state."""

        staged: dict[str, Any] = dict(state)
        staged["records_context"] = self._records.retrieve(staged)
        staged["knowledge_context"] = self._knowledge.retrieve(staged)
        staged["documentation_context"] = self._documentation.generate(staged)
        return {key: staged[key] for key in PREPARED_KEYS}


def is_prepared(state: WorkflowState, key: str) -> bool:
    """True when ``key`` was prepared before the transaction (and must not be redone)."""

    return state.get(key) is not None
