"""Aggregates all v1 endpoint routers into a single API router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    appointments,
    audit_events,
    auth,
    billing,
    clinical_documents,
    clinical_proposals,
    communication_drafts,
    counselling_sessions,
    encounters,
    health,
    intake_records,
    knowledge,
    medication_records,
    patient_files,
    patient_intake,
    patient_tasks,
    patients,
    pre_visit_summaries,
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
api_router.include_router(patient_intake.router)
api_router.include_router(pre_visit_summaries.router)
api_router.include_router(clinical_proposals.router)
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

# --- Phase 12: patient record extensions -----------------------------------
api_router.include_router(medication_records.router)
api_router.include_router(patient_files.router)
api_router.include_router(patient_files.file_router)
api_router.include_router(patient_files.deletion_router)
api_router.include_router(billing.router)
api_router.include_router(counselling_sessions.router)
