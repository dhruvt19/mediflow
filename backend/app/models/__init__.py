"""SQLAlchemy ORM models (persistence layer).

Importing this package ensures every model is registered on
``Base.metadata`` — required for Alembic autogenerate to see all tables.
Every model module must therefore be imported here; ``alembic/env.py``
imports this package (and nothing else) for exactly that reason.
"""

from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.clinical_document import ClinicalDocument
from app.models.clinical_proposal import ClinicalProposal
from app.models.communication_draft import CommunicationDraft
from app.models.counselling_session import CounsellingSession
from app.models.document_revision import DocumentRevision
from app.models.encounter import Encounter
from app.models.idempotency_key import IdempotencyKey
from app.models.intake_record import IntakeRecord
from app.models.invoice import Invoice, InvoiceLine
from app.models.knowledge_generation import KnowledgeGeneration
from app.models.medication_record import MedicationRecord
from app.models.patient import Patient
from app.models.patient_file import PatientFile
from app.models.patient_file_deletion import PatientFileDeletion
from app.models.patient_intake_session import PatientIntakeSession
from app.models.patient_task import PatientTask
from app.models.payment import Payment
from app.models.pre_visit_summary import PreVisitSummary
from app.models.proposal_decision import ProposalDecision
from app.models.user import User
from app.models.workflow_action_execution import WorkflowActionExecution

__all__ = [
    "Appointment",
    "AuditEvent",
    "ClinicalDocument",
    "ClinicalProposal",
    "CommunicationDraft",
    "CounsellingSession",
    "DocumentRevision",
    "Encounter",
    "IdempotencyKey",
    "IntakeRecord",
    "KnowledgeGeneration",
    "Invoice",
    "InvoiceLine",
    "MedicationRecord",
    "Patient",
    "PatientFile",
    "PatientFileDeletion",
    "PatientIntakeSession",
    "PatientTask",
    "Payment",
    "PreVisitSummary",
    "ProposalDecision",
    "User",
    "WorkflowActionExecution",
]
