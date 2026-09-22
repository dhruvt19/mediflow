"""SQLAlchemy ORM models (persistence layer).

Importing this package ensures every model is registered on
``Base.metadata`` — required for Alembic autogenerate to see all tables.
"""

from app.models.appointment import Appointment
from app.models.audit_event import AuditEvent
from app.models.clinical_document import ClinicalDocument
from app.models.communication_draft import CommunicationDraft
from app.models.document_revision import DocumentRevision
from app.models.encounter import Encounter
from app.models.idempotency_key import IdempotencyKey
from app.models.intake_record import IntakeRecord
from app.models.patient import Patient
from app.models.patient_task import PatientTask
from app.models.user import User
from app.models.workflow_action_execution import WorkflowActionExecution

__all__ = [
    "Appointment",
    "AuditEvent",
    "ClinicalDocument",
    "CommunicationDraft",
    "DocumentRevision",
    "Encounter",
    "IdempotencyKey",
    "IntakeRecord",
    "Patient",
    "PatientTask",
    "User",
    "WorkflowActionExecution",
]
