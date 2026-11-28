"""Dependencies for the Phase 3 orchestration layer.

The ``GraphRuntime`` is process-scoped infrastructure created once during
the application lifespan (see ``app.main``) — never a per-request or bare
module-level global (spec Sections 10, 18, 19). This module simply exposes
the single instance already stored on ``request.app.state`` through an
ordinary FastAPI dependency, exactly like every other service factory in
``app.dependencies.services``.
"""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.orchestration.runtime import GraphRuntime
from app.services.workflow_action_service import WorkflowActionService
from app.services.workflow_orchestration_service import WorkflowOrchestrationService


def get_graph_runtime(request: Request) -> GraphRuntime:
    runtime: GraphRuntime = request.app.state.graph_runtime
    return runtime


def get_workflow_orchestration_service(
    db: Session = Depends(get_db),
    graph_runtime: GraphRuntime = Depends(get_graph_runtime),
) -> WorkflowOrchestrationService:
    return WorkflowOrchestrationService(db, graph_runtime)


def get_workflow_action_service(
    db: Session = Depends(get_db),
    graph_runtime: GraphRuntime = Depends(get_graph_runtime),
) -> WorkflowActionService:
    return WorkflowActionService(db, graph_runtime)
