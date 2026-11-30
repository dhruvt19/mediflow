"""FastAPI factories that wire request-scoped services with their
dependencies (e.g. a database session). Kept separate from the service
classes themselves so ``app.services`` has no framework dependency."""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.dependencies.auth import get_current_user
from app.dependencies.db import get_db
from app.llm.client import create_llm_client
from app.models.user import User
from app.services.appointment_service import AppointmentService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthService
from app.services.billing_service import BillingService
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.clinical_proposal_decision_service import ClinicalProposalDecisionService
from app.services.clinical_proposal_generator import ClinicalProposalGenerator
from app.services.clinical_proposal_service import ClinicalProposalService
from app.services.communication_draft_service import CommunicationDraftService
from app.services.counselling_session_service import CounsellingSessionService
from app.services.document_fact_extractor import DocumentFactExtractor
from app.services.encounter_service import EncounterService
from app.services.file_storage import LocalFileStorage
from app.services.idempotency_service import IdempotencyService
from app.services.intake_questioning import (
    FallbackAnswerInterpreter,
    LlmAnswerInterpreter,
    QuestionPlanner,
    QuestionSelector,
)
from app.services.intake_service import IntakeService
from app.services.medication_record_service import MedicationService
from app.services.patient_file_service import PatientFileService
from app.services.patient_history_service import PatientHistoryService
from app.services.patient_intake_service import PatientIntakeService
from app.services.patient_service import PatientService
from app.services.patient_task_service import PatientTaskService
from app.services.pre_visit_summary_generator import PreVisitSummaryGenerator
from app.services.pre_visit_summary_service import PreVisitSummaryService
from app.services.user_service import UserService


def get_auth_service(
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
) -> AuthService:
    return AuthService(db, settings)


def get_patient_service(db: Session = Depends(get_db)) -> PatientService:
    return PatientService(db)


def get_patient_intake_service(db: Session = Depends(get_db)) -> PatientIntakeService:
    """Wire the intake workflow with the project's shared LLM adapter.

    The LLM only words questions and extracts explicitly stated facts; a
    provider outage degrades to deterministic behaviour, never to invented
    content.
    """

    llm_client = create_llm_client(get_settings())
    planner = QuestionPlanner()
    return PatientIntakeService(
        db,
        question_selector=QuestionSelector(planner, llm_client=llm_client),
        answer_interpreter=FallbackAnswerInterpreter(LlmAnswerInterpreter(llm_client)),
    )


def get_patient_history_service(db: Session = Depends(get_db)) -> PatientHistoryService:
    return PatientHistoryService(db)


def get_clinical_proposal_decision_service(
    db: Session = Depends(get_db),
) -> ClinicalProposalDecisionService:
    return ClinicalProposalDecisionService(db)


def get_clinical_proposal_service(db: Session = Depends(get_db)) -> ClinicalProposalService:
    """Wire proposal generation with the project's shared LLM adapter.

    The generator is optional: with no provider configured the service
    produces no proposals rather than fabricating any.
    """

    llm_client = create_llm_client(get_settings())
    return ClinicalProposalService(db, generator=ClinicalProposalGenerator(llm_client))


def get_pre_visit_summary_service(db: Session = Depends(get_db)) -> PreVisitSummaryService:
    """Wire the pre-visit summary workflow with the project's shared LLM adapter.

    The generator and the document extractor are optional collaborators: with
    no provider configured the service still produces the deterministic
    context and reports ``generation_status = degraded``.
    """

    llm_client = create_llm_client(get_settings())
    return PreVisitSummaryService(
        db,
        generator=PreVisitSummaryGenerator(llm_client),
        extractor=DocumentFactExtractor(llm_client),
    )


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


def get_idempotency_service(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> IdempotencyService:
    """Idempotency scoped to the request's user (AUD-040).

    Every idempotent route is authenticated; FastAPI resolves
    ``get_current_user`` once per request, so this adds no extra lookup.
    """

    return IdempotencyService(
        db,
        caller_id=current_user.id,
        retention=timedelta(hours=settings.idempotency_retention_hours),
    )


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)


# --- Phase 12: patient record extensions -----------------------------------


def get_medication_service(db: Session = Depends(get_db)) -> MedicationService:
    return MedicationService(db)


def get_billing_service(db: Session = Depends(get_db)) -> BillingService:
    return BillingService(db)


def get_counselling_session_service(
    db: Session = Depends(get_db),
) -> CounsellingSessionService:
    return CounsellingSessionService(db)


@lru_cache(maxsize=1)
def _build_file_storage(root: str) -> LocalFileStorage:
    """Build the process-wide blob store, once per configured root.

    The store is stateless (it resolves a directory and writes into it), but
    it is cached so the root is created at first use and its path resolved a
    single time rather than on every upload. ``lru_cache`` gives one instance
    per process without a mutable module-level global; tests that point
    ``file_storage_root`` at a temporary directory call ``cache_clear()``.
    """

    storage = LocalFileStorage(root)
    storage.ensure_root()
    return storage


def get_patient_file_service(db: Session = Depends(get_db)) -> PatientFileService:
    settings = get_settings()
    return PatientFileService(
        db,
        _build_file_storage(settings.file_storage_root),
        max_size_bytes=settings.file_max_size_bytes,
        allowed_content_types=settings.file_allowed_content_types,
    )
