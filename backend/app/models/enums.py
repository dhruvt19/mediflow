"""Constrained domain value types shared by models and schemas.

Kept separate from the model modules so that API schemas can import the
same enums without depending on the persistence layer.
"""

from __future__ import annotations

from enum import Enum


class UserRole(str, Enum):
    """The set of roles supported by MediFlow.

    Exactly two roles exist: ``doctor`` and ``admin``. Additional roles
    (e.g. nurse, receptionist) will be introduced in later phases only if
    the roadmap document explicitly requires them.
    """

    DOCTOR = "doctor"
    ADMIN = "admin"


class EncounterStatus(str, Enum):
    """Lifecycle of a patient encounter (visit).

    Transitions enforced server-side by ``EncounterService``:
        scheduled -> in_progress -> completed
        scheduled -> cancelled
        in_progress -> cancelled
    ``completed`` and ``cancelled`` are terminal.
    """

    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class IntakeValidationStatus(str, Enum):
    """Whether a manually-entered intake record has all required fields."""

    COMPLETE = "complete"
    INCOMPLETE = "incomplete"


class ClinicalDocumentType(str, Enum):
    """Supported manual clinical document types (Phase 2: manually authored)."""

    SOAP_NOTE = "soap_note"
    CONSULTATION_SUMMARY = "consultation_summary"
    REFERRAL_LETTER = "referral_letter"


class ClinicalDocumentStatus(str, Enum):
    """Canonical clinical-document lifecycle.

    Valid transitions (enforced by ``ClinicalDocumentService``):
        drafted        -> pending_review
        pending_review -> finalized
        pending_review -> rejected
        rejected       -> drafted   (confirmed: unlimited, no cap in Phase 2)
    ``finalized`` is terminal. There is no separate ``approved`` state —
    approval is recorded as an audit event; ``finalized`` is the resulting
    document state (see Phase 2 spec Section 10).
    """

    DRAFTED = "drafted"
    PENDING_REVIEW = "pending_review"
    FINALIZED = "finalized"
    REJECTED = "rejected"


class AppointmentStatus(str, Enum):
    """Lifecycle of an appointment.

    Transitions: scheduled -> completed, scheduled -> cancelled.
    ``completed`` and ``cancelled`` are terminal.
    """

    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class AuditOutcome(str, Enum):
    """Outcome recorded on an audit event."""

    SUCCESS = "success"
    FAILURE = "failure"


class AuditAction(str, Enum):
    """Stable, machine-readable audit action identifiers.

    Using an enum (rather than free-form strings) prevents typos/duplicated
    magic strings from creeping into audit metadata across services.
    """

    PATIENT_CREATED = "patient.created"
    PATIENT_UPDATED = "patient.updated"
    PATIENT_ACCESS_DENIED = "patient.access_denied"

    ENCOUNTER_CREATED = "encounter.created"
    ENCOUNTER_UPDATED = "encounter.updated"
    ENCOUNTER_STATUS_CHANGED = "encounter.status_changed"
    ENCOUNTER_ACCESS_DENIED = "encounter.access_denied"

    INTAKE_RECORD_CREATED = "intake_record.created"
    INTAKE_RECORD_UPDATED = "intake_record.updated"

    CLINICAL_DOCUMENT_CREATED = "clinical_document.created"
    CLINICAL_DOCUMENT_UPDATED = "clinical_document.updated"
    CLINICAL_DOCUMENT_SUBMITTED = "clinical_document.submitted_for_review"
    CLINICAL_DOCUMENT_FINALIZED = "clinical_document.finalized"
    CLINICAL_DOCUMENT_REJECTED = "clinical_document.rejected"
    CLINICAL_DOCUMENT_REOPENED = "clinical_document.reopened"

    APPOINTMENT_CREATED = "appointment.created"
    APPOINTMENT_UPDATED = "appointment.updated"
    APPOINTMENT_CANCELLED = "appointment.cancelled"
    APPOINTMENT_COMPLETED = "appointment.completed"

    # Phase 3: orchestration events. These record facts about the
    # LangGraph-driven workflow lifecycle itself (start/resume/decision/
    # outcome) — they are not a second clinical state machine and never
    # replace the Phase 2 ClinicalDocument audit actions above.
    WORKFLOW_STARTED = "workflow.started"
    WORKFLOW_HUMAN_REVIEW_DECIDED = "workflow.human_review_decided"
    WORKFLOW_COMPLETED = "workflow.completed"
    WORKFLOW_REJECTED = "workflow.rejected"
    WORKFLOW_FAILED = "workflow.failed"
    WORKFLOW_DRAFT_GENERATED = "workflow.draft_generated"
    WORKFLOW_REGENERATION_REQUESTED = "workflow.regeneration_requested"
    WORKFLOW_REGENERATION_COMPLETED = "workflow.regeneration_completed"
    WORKFLOW_REGENERATION_LIMIT_REACHED = "workflow.regeneration_limit_reached"

    WORKFLOW_ACTION_REQUESTED = "workflow.action_requested"
    WORKFLOW_ACTION_STARTED = "workflow.action_started"
    WORKFLOW_ACTION_SUCCEEDED = "workflow.action_succeeded"
    WORKFLOW_ACTION_FAILED = "workflow.action_failed"
    WORKFLOW_ACTION_DUPLICATE_PREVENTED = "workflow.action_duplicate_prevented"

    PATIENT_TASK_CREATED = "patient_task.created"
    PATIENT_MATCH_RESOLVED = "patient.match_resolved"
    PATIENT_HISTORY_ACCESSED = "patient.history_accessed"
    INTAKE_SESSION_STARTED = "intake_session.started"
    INTAKE_DEMOGRAPHICS_COLLECTED = "intake_session.demographics_collected"
    INTAKE_SYMPTOMS_COLLECTED = "intake_session.symptoms_collected"
    INTAKE_QUESTION_GENERATED = "intake_session.question_generated"
    INTAKE_ANSWER_RECORDED = "intake_session.answer_recorded"
    INTAKE_SESSION_COMPLETED = "intake_session.completed"
    PRE_VISIT_SUMMARY_GENERATED = "pre_visit_summary.generated"
    PRE_VISIT_SUMMARY_DEGRADED = "pre_visit_summary.degraded"
    PRE_VISIT_SUMMARY_GENERATION_FAILED = "pre_visit_summary.generation_failed"
    PRE_VISIT_SUMMARY_VALIDATION_FAILED = "pre_visit_summary.validation_failed"
    PRE_VISIT_SUMMARY_ACCESSED = "pre_visit_summary.accessed"
    CLINICAL_PROPOSAL_GENERATED = "clinical_proposal.generated"
    CLINICAL_PROPOSAL_DECIDED = "clinical_proposal.decided"
    CLINICAL_PROPOSAL_ACCESSED = "clinical_proposal.accessed"
    COMMUNICATION_DRAFT_CREATED = "communication_draft.created"

    # Phase 9: MCP tool invocations. These record the capability boundary,
    # not a second clinical mutation log. Read tools do not add domain rows.
    MCP_TOOL_REQUESTED = "mcp.tool.requested"
    MCP_TOOL_SUCCEEDED = "mcp.tool.succeeded"
    MCP_TOOL_FAILED = "mcp.tool.failed"
    MCP_TOOL_DENIED = "mcp.tool.denied"


class WorkflowActionType(str, Enum):
    """Closed set of deterministic workflow actions.

    Unknown values are rejected at the API boundary and again by the
    dispatcher. There is no path from free text or model output to a handler.
    """

    CREATE_FOLLOW_UP_APPOINTMENT = "create_follow_up_appointment"
    CREATE_PATIENT_TASK = "create_patient_task"
    GENERATE_PATIENT_COMMUNICATION_DRAFT = "generate_patient_communication_draft"


class WorkflowActionStatus(str, Enum):
    """Lifecycle of one action execution.

    Valid transitions live in ``app.workflow_actions.transitions``:
        pending  -> running
        running  -> succeeded
        running  -> failed
        failed   -> running   (retry only when no side effect was stored)
    ``succeeded`` is terminal.
    """

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class PatientTaskStatus(str, Enum):
    """Lifecycle of a patient task created by the action engine.

    Phase 8 only creates ``open`` tasks. ``completed`` and ``cancelled``
    exist so the column is a real status, not a boolean. No transition
    API is provided in this phase.
    """

    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CommunicationDraftType(str, Enum):
    """Category of a patient communication draft. Not a delivery channel."""

    PATIENT_MESSAGE = "patient_message"
    FOLLOW_UP_SUMMARY = "follow_up_summary"
    CARE_INSTRUCTION = "care_instruction"


class CommunicationDraftStatus(str, Enum):
    """A communication draft is never sent. ``draft`` is the only status."""

    DRAFT = "draft"


class PatientIntakeSessionStatus(str, Enum):
    """Explicit state machine for one patient-intake session (Phase 11A)."""

    IDENTIFYING = "identifying"
    NEEDS_DEMOGRAPHICS = "needs_demographics"
    NEEDS_SYMPTOMS = "needs_symptoms"
    QUESTIONING = "questioning"
    READY_FOR_REVIEW = "ready_for_review"
    COMPLETED = "completed"
    ABANDONED = "abandoned"
