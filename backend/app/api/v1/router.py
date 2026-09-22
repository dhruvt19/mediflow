"""Aggregates all v1 endpoint routers into a single API router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    appointments,
    audit_events,
    auth,
    clinical_documents,
    communication_drafts,
    encounters,
    health,
    intake_records,
    knowledge,
    patient_tasks,
    patients,
    protected,
    users,
    workflow_actions,
    workflows,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(protected.router)
api_router.include_router(patients.router)
api_router.include_router(encounters.router)
api_router.include_router(intake_records.router)
api_router.include_router(clinical_documents.router)
api_router.include_router(clinical_documents.document_router)
api_router.include_router(appointments.router)
api_router.include_router(audit_events.router)
api_router.include_router(workflows.router)
api_router.include_router(workflow_actions.router)
api_router.include_router(patient_tasks.router)
api_router.include_router(communication_drafts.router)
api_router.include_router(knowledge.router)
