"""FastAPI factories that wire request-scoped services with their
dependencies (e.g. a database session). Kept separate from the service
classes themselves so ``app.services`` has no framework dependency."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.services.appointment_service import AppointmentService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.communication_draft_service import CommunicationDraftService
from app.services.encounter_service import EncounterService
from app.services.idempotency_service import IdempotencyService
from app.services.intake_service import IntakeService
from app.services.patient_service import PatientService
from app.services.patient_task_service import PatientTaskService
from app.services.user_service import UserService


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    return AuthService(db)


def get_patient_service(db: Session = Depends(get_db)) -> PatientService:
    return PatientService(db)


def get_patient_task_service(db: Session = Depends(get_db)) -> PatientTaskService:
    return PatientTaskService(db)


def get_communication_draft_service(db: Session = Depends(get_db)) -> CommunicationDraftService:
    return CommunicationDraftService(db)


def get_encounter_service(db: Session = Depends(get_db)) -> EncounterService:
    return EncounterService(db)


def get_intake_service(db: Session = Depends(get_db)) -> IntakeService:
    return IntakeService(db)


def get_clinical_document_service(db: Session = Depends(get_db)) -> ClinicalDocumentService:
    return ClinicalDocumentService(db)


def get_appointment_service(db: Session = Depends(get_db)) -> AppointmentService:
    return AppointmentService(db)


def get_audit_service(db: Session = Depends(get_db)) -> AuditService:
    return AuditService(db)


def get_idempotency_service(db: Session = Depends(get_db)) -> IdempotencyService:
    return IdempotencyService(db)


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)
