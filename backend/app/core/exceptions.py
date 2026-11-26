"""Application-level exception hierarchy and centralized error handling.

Business/domain code should raise one of the exceptions defined here instead
of a raw ``HTTPException`` or a generic ``Exception``. Handlers registered by
:func:`register_exception_handlers` translate every raised exception —
whether ours, FastAPI's own validation errors, or anything unexpected — into
the single consistent error envelope described in the project specification:
``{ error_code, message, correlation_id }``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.core.validation_errors import safe_validation_details
from app.schemas.common import ErrorResponse

logger = get_logger(__name__)

if TYPE_CHECKING:
    from fastapi import FastAPI
    from starlette.requests import Request


class AppError(Exception):
    """Base class for all expected, handled application errors.

    Attributes:
        status_code: HTTP status code to return.
        error_code: Stable, machine-readable identifier for API consumers.
        message: Human-readable, client-safe description of the problem.
    """

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "bad_request"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        self.message = message
        if error_code is not None:
            self.error_code = error_code
        super().__init__(message)


class InvalidCredentialsError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "invalid_credentials"

    def __init__(self, message: str = "Incorrect email or password.") -> None:
        super().__init__(message)


class InactiveUserError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "inactive_user"

    def __init__(self, message: str = "This user account is inactive.") -> None:
        super().__init__(message)


class InvalidTokenError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "invalid_token"

    def __init__(self, message: str = "Could not validate credentials.") -> None:
        super().__init__(message)


class NotAuthenticatedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "not_authenticated"

    def __init__(self, message: str = "Authentication is required.") -> None:
        super().__init__(message)


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "permission_denied"

    def __init__(self, message: str = "You do not have permission to perform this action.") -> None:
        super().__init__(message)


class DuplicateEmailError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "duplicate_email"

    def __init__(self, message: str = "A user with this email already exists.") -> None:
        super().__init__(message)


class UserNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "user_not_found"

    def __init__(self, message: str = "User not found.") -> None:
        super().__init__(message)


# --- Phase 2: not-found errors -------------------------------------------
#
# IMPORTANT (confirmed Phase 2 decision, Section 19): these are also raised
# when a resource *exists* but the caller is not authorized to see it via
# ownership/assignment scoping (the classic IDOR case) — never a distinct
# "403 you can't see this" response, so an attacker cannot distinguish
# "does not exist" from "exists but isn't yours" by response shape alone.
# ``PermissionDeniedError`` (403, above) is reserved for the different case
# of a role that can *never* perform an action regardless of ownership
# (e.g. an admin calling a doctor-only finalize endpoint).


class PatientNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "patient_not_found"

    def __init__(self, message: str = "Patient not found.") -> None:
        super().__init__(message)


class DuplicatePatientError(AppError):
    """A patient with the same identity already exists."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "duplicate_patient"


class AmbiguousPatientMatchError(AppError):
    """Identity resolution found more than one plausible existing patient."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "ambiguous_patient_match"


class IntakeSessionNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "intake_session_not_found"

    def __init__(self, message: str = "Intake session not found.") -> None:
        super().__init__(message)


class InvalidIntakeStateError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "invalid_intake_state"


class DemographicsRequiredError(AppError):
    """A new-patient intake cannot proceed without required demographics."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "demographics_required"


class PreVisitSummaryNotFoundError(AppError):
    """A pre-visit summary does not exist, or is not visible to this caller.

    Deliberately the same 404 for both: an unauthorized id must be
    indistinguishable from one that does not exist.
    """

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "pre_visit_summary_not_found"

    def __init__(self, message: str = "Pre-visit summary not found.") -> None:
        super().__init__(message)


class ClinicalProposalNotFoundError(AppError):
    """A clinical proposal does not exist, or is not visible to this caller.

    Same 404 for both cases: an unauthorized proposal id must be
    indistinguishable from one that does not exist.
    """

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "clinical_proposal_not_found"

    def __init__(self, message: str = "Clinical proposal not found.") -> None:
        super().__init__(message)


class InvalidProposalModificationError(AppError):
    """A clinician's modification is outside the proposal contract."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_proposal_modification"

    def __init__(
        self, message: str = "The proposed modification is not an acceptable proposal change."
    ) -> None:
        super().__init__(message)


class EncounterNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "encounter_not_found"

    def __init__(self, message: str = "Encounter not found.") -> None:
        super().__init__(message)


class IntakeRecordNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "intake_record_not_found"

    def __init__(self, message: str = "Intake record not found.") -> None:
        super().__init__(message)


class ClinicalDocumentNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "clinical_document_not_found"

    def __init__(self, message: str = "Clinical document not found.") -> None:
        super().__init__(message)


class AppointmentNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "appointment_not_found"

    def __init__(self, message: str = "Appointment not found.") -> None:
        super().__init__(message)


# --- Phase 2: business-rule / state errors --------------------------------


class InvalidStateTransitionError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "invalid_state_transition"

    def __init__(self, message: str = "This state transition is not allowed.") -> None:
        super().__init__(message)


class ConcurrentModificationError(AppError):
    """Raised when an optimistic-concurrency (version) check fails.

    Signals that another request modified the resource in between the
    caller reading it and attempting to write — the caller must re-fetch
    and retry rather than the write silently overwriting a concurrent
    change (see Phase 2 spec Section 11).
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "concurrent_modification"

    def __init__(
        self, message: str = "This resource was modified by another request. Please retry."
    ) -> None:
        super().__init__(message)


class AppointmentOverlapError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "appointment_overlap"

    def __init__(
        self, message: str = "This doctor already has an appointment during that time."
    ) -> None:
        super().__init__(message)


class DatabaseConstraintError(AppError):
    """A database constraint failed, and it is not an appointment overlap."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "database_constraint_violation"

    def __init__(
        self,
        message: str = "The request could not be saved because it violates a database constraint.",
    ) -> None:
        super().__init__(message)


class TransactionRetryableError(AppError):
    """Deadlock, serialization failure, or an already-aborted transaction.

    The caller must retry the whole request. This is not an appointment overlap.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "transaction_retryable"

    def __init__(
        self,
        message: str = (
            "The request could not be completed because of a transient database "
            "conflict. Please retry."
        ),
    ) -> None:
        super().__init__(message)


class DatabaseUnavailableError(AppError):
    """The application database cannot serve requests right now."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "database_unavailable"

    def __init__(self, message: str = "The database is unavailable. Try again later.") -> None:
        super().__init__(message)


class InvalidSchedulingDataError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_scheduling_data"

    def __init__(self, message: str = "The provided scheduling data is invalid.") -> None:
        super().__init__(message)


class InvalidEncounterReferenceError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_encounter_reference"

    def __init__(self, message: str = "The referenced encounter is invalid.") -> None:
        super().__init__(message)


class InvalidUserReferenceError(AppError):
    """A ``*_by_id`` / ``counsellor_id`` style reference is not a usable user.

    A 400 (not a 404) because the *request* is malformed: it names a user who
    does not exist, is inactive, or does not hold the role the field requires.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_user_reference"

    def __init__(self, message: str = "The referenced user is invalid.") -> None:
        super().__init__(message)


class RejectionReasonRequiredError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "rejection_reason_required"

    def __init__(self, message: str = "A non-empty rejection reason is required.") -> None:
        super().__init__(message)


class IdempotencyKeyReplayInProgressError(AppError):
    """A concurrent request with the same idempotency key is still in
    flight — the original hasn't committed a response yet."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "idempotency_key_replay_in_progress"

    def __init__(
        self,
        message: str = (
            "A request with this idempotency key is already being processed. Please retry."
        ),
    ) -> None:
        super().__init__(message)


class IdempotencyKeyReusedError(AppError):
    """The same idempotency key was reused for a different request payload
    on the same endpoint."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "idempotency_key_reused"

    def __init__(
        self,
        message: str = "This idempotency key was already used with a different request.",
    ) -> None:
        super().__init__(message)


# --- Phase 3: orchestration/workflow errors -------------------------------
#
# Same non-disclosing philosophy as the Phase 2 not-found errors above:
# WorkflowNotFoundError is also raised when a workflow exists but the
# caller is not authorized to see it (IDOR case), never a distinct 403.


class WorkflowNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "workflow_not_found"

    def __init__(self, message: str = "Workflow not found.") -> None:
        super().__init__(message)


class WorkflowAlreadyExistsError(AppError):
    """Raised when a workflow is already running/completed for this
    encounter — Phase 3 supports exactly one workflow lifecycle per
    encounter (see README "Known limitations (Phase 3)")."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "workflow_already_exists"

    def __init__(self, message: str = "A workflow already exists for this encounter.") -> None:
        super().__init__(message)


class WorkflowNotResumableError(AppError):
    """Raised when a resume is attempted on a workflow that is not
    currently paused waiting for human review (already resumed, already
    completed/rejected, or never reached the review step)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "workflow_not_resumable"

    def __init__(
        self,
        message: str = "This workflow is not currently waiting for human review.",
    ) -> None:
        super().__init__(message)


class WorkflowRejectionReasonRequiredError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "workflow_rejection_reason_required"

    def __init__(
        self, message: str = "A non-empty rejection reason is required to reject a workflow."
    ) -> None:
        super().__init__(message)


class InvalidWorkflowStateError(AppError):
    """Raised when required orchestration-state identifiers are missing or
    malformed before Records Retrieval can authorize and load records."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_workflow_state"

    def __init__(
        self, message: str = "The workflow state is missing required identifiers."
    ) -> None:
        super().__init__(message)


class WorkflowExecutionError(AppError):
    """Raised when the LangGraph runtime itself fails unexpectedly while
    starting/resuming a workflow (a distinct infrastructure failure, not a
    business validation error) — the underlying exception is logged
    server-side with the correlation id but never leaked to the client."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "workflow_execution_failed"

    def __init__(self, message: str = "The workflow failed to execute.") -> None:
        super().__init__(message)


class WorkflowDraftInvalidError(AppError):
    """Raised when workflow approval is attempted without a real,
    domain-valid documentation draft in checkpointed state."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "workflow_draft_invalid"

    def __init__(
        self, message: str = "A valid generated documentation draft is required before approval."
    ) -> None:
        super().__init__(message)


class WorkflowApproveNotAllowedError(AppError):
    """Only the assigned doctor may approve-and-persist an AI-generated draft."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "workflow_approve_not_allowed"

    def __init__(
        self,
        message: str = "Only the assigned doctor may approve this workflow draft.",
    ) -> None:
        super().__init__(message)


class WorkflowRegenerateNotAllowedError(AppError):
    """Only the assigned doctor may request bounded regeneration."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "workflow_regenerate_not_allowed"

    def __init__(
        self,
        message: str = "Only the assigned doctor may regenerate this workflow draft.",
    ) -> None:
        super().__init__(message)


class WorkflowRegenerationLimitReachedError(AppError):
    """Raised when reject-to-regenerate is requested after the server-side cap."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "workflow_regeneration_limit_reached"

    def __init__(
        self,
        message: str = (
            "The maximum number of documentation regenerations for this workflow "
            "has been reached."
        ),
    ) -> None:
        super().__init__(message)


# --- Phase 8: workflow action engine --------------------------------------


class WorkflowActionNotAllowedError(AppError):
    """Admin and any non-assigned doctor may not execute a clinical action."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "workflow_action_not_allowed"

    def __init__(
        self,
        message: str = "Only the assigned doctor may execute a workflow action.",
    ) -> None:
        super().__init__(message)


class WorkflowActionApprovalRequiredError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "workflow_action_approval_required"

    def __init__(
        self,
        message: str = "The assigned doctor must approve the workflow before an action can run.",
    ) -> None:
        super().__init__(message)


class WorkflowActionUnsupportedError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "workflow_action_unsupported"

    def __init__(self, message: str = "This workflow action is not supported.") -> None:
        super().__init__(message)


class WorkflowActionValidationError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "workflow_action_invalid"

    def __init__(self, message: str = "The workflow action input is invalid.") -> None:
        super().__init__(message)


class WorkflowActionExecutionError(AppError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "workflow_action_execution_failed"

    def __init__(self, message: str = "The workflow action could not be completed.") -> None:
        super().__init__(message)


class PatientTaskNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "patient_task_not_found"

    def __init__(self, message: str = "Patient task not found.") -> None:
        super().__init__(message)


class CommunicationDraftNotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "communication_draft_not_found"

    def __init__(self, message: str = "Communication draft not found.") -> None:
        super().__init__(message)


# --- Phase 6: LLM provider errors ----------------------------------------


class LlmNotConfiguredError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "llm_not_configured"

    def __init__(self, message: str = "The LLM provider is not configured.") -> None:
        super().__init__(message)


class LlmProviderError(AppError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_code = "llm_provider_failed"

    def __init__(self, message: str = "The language model provider failed.") -> None:
        super().__init__(message)


class LlmUnavailableError(LlmProviderError):
    """A complete provider 503 response; retry only after bounded backoff."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    def __init__(self, *, retry_after: int | None = None) -> None:
        super().__init__("The AI provider is temporarily busy. Please try again shortly.")
        if retry_after is not None:
            self.retry_after = retry_after


class LlmFatalProviderError(AppError):
    """Non-retryable provider failure (for example HTTP 401/400)."""

    status_code = status.HTTP_502_BAD_GATEWAY
    error_code = "llm_provider_failed"

    def __init__(self, message: str = "The language model provider rejected the request.") -> None:
        super().__init__(message)


class LlmTimeoutError(LlmProviderError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    error_code = "llm_timeout"

    def __init__(self, message: str = "The language model provider timed out.") -> None:
        super().__init__(message)


class LlmRateLimitError(LlmProviderError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "llm_rate_limited"

    def __init__(
        self, message: str = "The language model provider rate-limited the request."
    ) -> None:
        super().__init__(message)


class LlmSchemaError(LlmProviderError):
    status_code = status.HTTP_502_BAD_GATEWAY
    error_code = "llm_schema_invalid"

    def __init__(
        self, message: str = "The language model returned invalid structured output."
    ) -> None:
        super().__init__(message)


# --- Phase 5: Hybrid RAG retrieval errors ---------------------------------
#
# Knowledge retrieval is independent of LangGraph. Client-facing messages
# never include raw Qdrant/Elasticsearch exception text.


class KnowledgeQueryInvalidError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "knowledge_query_invalid"

    def __init__(self, message: str = "The knowledge retrieval query is invalid.") -> None:
        super().__init__(message)


class KnowledgeBackendUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "knowledge_backend_unavailable"

    def __init__(self, message: str = "A knowledge retrieval backend is unavailable.") -> None:
        super().__init__(message)


class KnowledgeNotInitializedError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "knowledge_not_initialized"

    def __init__(
        self,
        message: str = "The knowledge retrieval indexes are not initialized.",
    ) -> None:
        super().__init__(message)


class KnowledgeEmbeddingError(AppError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "knowledge_embedding_failed"

    def __init__(self, message: str = "Failed to generate embeddings for the query.") -> None:
        super().__init__(message)


class KnowledgeIngestionError(AppError):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "knowledge_ingestion_failed"

    def __init__(self, message: str = "Knowledge corpus ingestion failed.") -> None:
        super().__init__(message)


class KnowledgeSnapshotInvalidError(AppError):
    """A knowledge snapshot cannot be published as given (e.g. duplicate documents)."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "knowledge_snapshot_invalid"

    def __init__(self, message: str = "The knowledge snapshot is invalid.") -> None:
        super().__init__(message)


class KnowledgePublicationConflictError(AppError):
    """The active knowledge generation changed while a new one was being staged."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "knowledge_publication_conflict"

    def __init__(
        self,
        message: str = "Another knowledge generation was published first; retry the ingestion.",
    ) -> None:
        super().__init__(message)


class KnowledgeGenerationNotFoundError(AppError):
    """A requested knowledge generation does not exist or cannot be (re)activated."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "knowledge_generation_not_found"

    def __init__(
        self,
        message: str = "The knowledge generation does not exist or cannot be activated.",
    ) -> None:
        super().__init__(message)


# --- Phase 12: patient record extensions -----------------------------------
#
# Same non-disclosing philosophy as the Phase 2 not-found errors above: every
# `*NotFoundError` here is also raised when a row exists but the caller is not
# authorized to see it, so an unauthorized id is indistinguishable from one
# that does not exist.


class MedicationRecordNotFoundError(AppError):
    """A medication record does not exist, or is not visible to this caller."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "medication_record_not_found"

    def __init__(self, message: str = "Medication record not found.") -> None:
        super().__init__(message)


class InvalidMedicationDataError(AppError):
    """Medication history data that is syntactically valid but nonsensical."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_medication_data"

    def __init__(self, message: str = "The provided medication data is invalid.") -> None:
        super().__init__(message)


class InvalidCounsellingDataError(AppError):
    """Counselling data that is syntactically valid but internally inconsistent."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_counselling_data"

    def __init__(self, message: str = "The provided counselling data is invalid.") -> None:
        super().__init__(message)


class PatientFileNotFoundError(AppError):
    """A patient file does not exist, or is not visible to this caller."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "patient_file_not_found"

    def __init__(self, message: str = "Patient file not found.") -> None:
        super().__init__(message)


class PatientFileDeletionNotFoundError(AppError):
    """A physical-deletion job for an attachment does not exist."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "patient_file_deletion_not_found"

    def __init__(self, message: str = "Patient file deletion job not found.") -> None:
        super().__init__(message)


class PatientFileTooLargeError(AppError):
    """The uploaded file exceeds the configured maximum size.

    Raised before a single byte is written to storage, so a rejected upload
    can never leave an orphaned object behind.
    """

    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    error_code = "patient_file_too_large"

    def __init__(self, message: str = "The uploaded file is too large.") -> None:
        super().__init__(message)


class UnsupportedFileTypeError(AppError):
    """The uploaded file's content type is not on the allow-list."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "unsupported_file_type"

    def __init__(
        self, message: str = "This file type cannot be attached to a patient record."
    ) -> None:
        super().__init__(message)


class FileStorageError(AppError):
    """The file storage backend could not store or retrieve an object.

    Deliberately generic: the client is never told whether the failure was a
    permissions problem, a full disk, or a missing object, because that
    detail belongs in the server log, not in an API response.
    """

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    error_code = "file_storage_failed"

    def __init__(self, message: str = "The file could not be stored or retrieved.") -> None:
        super().__init__(message)


class InvoiceNotFoundError(AppError):
    """An invoice does not exist, or is not visible to this caller."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "invoice_not_found"

    def __init__(self, message: str = "Invoice not found.") -> None:
        super().__init__(message)


class InvoiceHasNoLinesError(AppError):
    """An invoice cannot be issued while it has no chargeable lines."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invoice_has_no_lines"

    def __init__(self, message: str = "An invoice with no lines cannot be issued.") -> None:
        super().__init__(message)


class InvalidInvoiceDataError(AppError):
    """Invoice data that is syntactically valid but internally inconsistent."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "invalid_invoice_data"

    def __init__(self, message: str = "The provided invoice data is invalid.") -> None:
        super().__init__(message)


class PaymentAmountInvalidError(AppError):
    """A payment is zero/negative, or exceeds the invoice's outstanding balance."""

    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "payment_amount_invalid"

    def __init__(self, message: str = "The payment amount is invalid.") -> None:
        super().__init__(message)


class InvoiceNotPayableError(AppError):
    """A payment was posted against an invoice that cannot accept one.

    Distinct from an invalid state transition: this is specifically "you
    cannot put money on this invoice", not "this invoice cannot change".
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "invoice_not_payable"

    def __init__(self, message: str = "This invoice cannot accept a payment.") -> None:
        super().__init__(message)


class CounsellingSessionNotFoundError(AppError):
    """A counselling session does not exist, or is not visible to this caller."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "counselling_session_not_found"

    def __init__(self, message: str = "Counselling session not found.") -> None:
        super().__init__(message)


def _correlation_id_from(request: Request) -> str:
    return cast(str, getattr(request.state, "correlation_id", "unknown"))


def register_exception_handlers(app: FastAPI) -> None:
    """Register all exception handlers on the given FastAPI application."""

    from fastapi.exceptions import RequestValidationError
    from fastapi.responses import JSONResponse

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        from app.core.observability import error_category

        request.state.error_category = error_category(exc)
        return JSONResponse(
            headers={"Retry-After": str(exc.retry_after), "Cache-Control": "no-store"}
            if hasattr(exc, "retry_after")
            else None,
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code=exc.error_code,
                message=exc.message,
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = safe_validation_details(list(exc.errors()), exc.body)
        request.state.error_category = "validation"
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=ErrorResponse(
                error_code="validation_error",
                message="The request contains invalid data.",
                correlation_id=_correlation_id_from(request),
                details=sanitized_errors,
            ).model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error_code="http_error",
                message=str(exc.detail),
                correlation_id=_correlation_id_from(request),
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # Emit safe diagnostics once; lower observed boundaries may already
        # have recorded this failure. Never serialize an exception chain.
        correlation_id = _correlation_id_from(request)
        chain: BaseException | None = exc
        logged = False
        while chain is not None:
            logged = logged or getattr(chain, "_telemetry_logged", False)
            chain = chain.__cause__
        if not logged:
            logger.error(
                "Unhandled exception",
                extra={
                    "event": "request.unexpected_error",
                    "correlation_id": correlation_id,
                    "error_type": type(exc).__name__,
                    "error_category": "internal",
                },
            )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error_code="internal_server_error",
                message="An unexpected error occurred.",
                correlation_id=correlation_id,
            ).model_dump(),
        )
