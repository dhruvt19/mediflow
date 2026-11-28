"""Deterministic mapping between a Phase 2 encounter and its Phase 3
workflow/LangGraph thread identity.

Confirmed Phase 3 design decision (spec Section 52.2, Option A): there is
NO separate ``workflow_executions`` table. A workflow's identity is
derived deterministically from its owning encounter's id via UUID5, so:

  * the same encounter always maps to the same ``workflow_id``/
    ``thread_id`` — stable across process restarts, with no extra
    identity that needs to be persisted separately from the encounter
    itself (Section 8: "the thread_id must be stable for the workflow
    execution being resumed... do not generate a new thread ID every time
    a resume request is made").
  * ``workflow_id`` is never patient email/name/other mutable business
    data (Section 8) — it is derived purely from the encounter's
    surrogate UUID primary key, which is itself non-disclosing.
  * ``workflow_id`` and the LangGraph ``thread_id`` are the same value.
    This is safe to hand to LangGraph, but it is a *different* UUID from
    ``encounter_id`` (UUID5 is not invertible), so a workflow_id cannot be
    trivially mistaken for or substituted with an encounter_id.

Authorization implication: because there is no workflow table, looking up
"which encounter does this workflow belong to" requires reading the
workflow's own persisted state (via ``GraphRuntime.get_state``) and then
re-authorizing through ``EncounterService.get_scoped_encounter`` — see
``WorkflowOrchestrationService`` — rather than querying any of LangGraph's
internal checkpoint tables directly.

Scope limitation (explicitly documented, not an oversight): one encounter
maps to exactly one workflow lifecycle in Phase 3. Starting a second
workflow for the same encounter after a prior one reached a terminal
state (completed/rejected/failed) is out of scope for this phase — see
README "Known limitations (Phase 3)".
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

# Fixed, private namespace UUID used to derive workflow ids from encounter
# ids. This is a constant, not a secret — generated once with `uuid4()`
# and hardcoded so the mapping is stable across processes/machines,
# exactly like `uuid.NAMESPACE_URL` is a fixed constant in the stdlib.
WORKFLOW_ID_NAMESPACE = uuid.UUID("c9c3d3d0-3b9e-4c1e-9c1a-8e6a2c9a2f10")


def compute_workflow_id(encounter_id: uuid.UUID) -> uuid.UUID:
    """Derive the stable workflow id (== LangGraph thread id) for an
    encounter. Deterministic: calling this twice with the same
    ``encounter_id`` always returns the same UUID."""

    return uuid.uuid5(WORKFLOW_ID_NAMESPACE, str(encounter_id))


def thread_config(workflow_id: uuid.UUID) -> RunnableConfig:
    """Build the LangGraph ``RunnableConfig`` for a given workflow id."""

    return {"configurable": {"thread_id": str(workflow_id)}}
