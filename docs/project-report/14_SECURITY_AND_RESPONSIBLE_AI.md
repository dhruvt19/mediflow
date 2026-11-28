# Security, privacy and responsible AI

## Implemented application controls

Passwords are hashed with bcrypt; the API issues expiring signed JWTs using a configured HMAC algorithm. Authentication resolves the user from PostgreSQL and denies inactive users, so role and activation are not trusted solely from stale token contents. Reusable role dependencies admit doctor/admin combinations; services then enforce actual patient care relationships or encounter assignment. A doctor may read shared patient context through an assigned encounter or a non-cancelled appointment; some encounter-specific operations use the stricter assigned-doctor boundary.

Patient-scoped helpers deliberately return the same not-found class for invisible and missing resources. Cross-entity reference validation rejects mismatched patient/encounter anchors. Version guards reject stale clinical documents, intake state and proposal decisions. Appointment exclusion constraints and invoice row locks protect races beyond sequential validation. Explicit actions use approval checks, current ownership, canonical parameters, a logical uniqueness constraint and a PostgreSQL advisory transaction lock.

Next.js retains tokens in HttpOnly SameSite cookies, enables Secure in production, and uses server-only session resolution. CORS uses configured origins. Payload middleware and DTO field limits bound requests; usage controls include per-user/global budgets, concurrency leases, input bytes, output tokens and a persistent local SQLite admission store. That store's enforcement scope is one host. Distributing containers across independent hosts does not automatically create one global quota.

Settings reject insecure production/staging configuration and hide sensitive validation inputs. Elasticsearch/Qdrant runtime and ingestion credentials have separate configuration paths. Source Compose binds specified development services to loopback. These controls describe the source; existing shared services may still use older settings. Source binding changes do not prove an already-running deployment was updated.

File storage generates server-side UUID names, validates extensions/containment, hashes content and caps writes while streaming. Declared MIME acceptance is not content inspection, antivirus or a guarantee the bytes are safe. Uploaded files remain untrusted opaque data. Logs and error handlers aim to record safe categories/correlation metadata rather than prompts, credentials or raw validation inputs.

## Implemented AI controls

Data/instruction delimiters, structured JSON contracts, local schema validation, citation allow-lists, patient-assertion grounding, provenance checks, bounded regeneration and deterministic proposal safety validation constrain output. Generation components do not own DB connections or tool/action authority. MCP has a closed read-only registry with capability profiles and bounded query/output behavior. Human review precedes accepted workflow output, and real actions are separate authorized requests.

## Missing or unverified controls and residual risks

There is no verified SSO/MFA or institutional identity lifecycle implementation. No universal token revocation/refresh scheme, multi-host admission service, comprehensive CSRF/penetration-test result, managed secrets service, encrypted storage deployment, antivirus pipeline, row-level-security deployment, regulatory certification or clinical-safety study is established here. Their absence from this report is not proof every external environment lacks them; it identifies missing repository/execution evidence.

A narrow clinical assertion validator can miss paraphrases, temporal errors or novel attacks. Corpus poisoning, mistaken guideline versions, irrelevant nonempty retrieval, cross-store inconsistency, overbroad operational privileges and provider disclosure remain material risks. Prompt boundaries and JSON schemas cannot by themselves establish clinical correctness. Human review remains a control requiring qualified reviewers and measurable usability.

Historical Stage 4 reporting records an older shared Elasticsearch endpoint anonymously accessible during that stage. This report did not probe it and does not present that historical observation as the current network state. The report also did not run a fresh dependency advisory scan, so no current vulnerability-free claim is made. Hosted CI and remote branch-protection state were not queried.

## Error-class mapping

The following mappings are extracted from exception class assignments. Some subclasses inherit status/error behavior; unlisted inherited values require reading the base class. These mappings explain runtime responses beyond OpenAPI's success/validation declarations.

| Exception | Line | HTTP status | Error code | Meaning |
| --- | --- | --- | --- | --- |
| AppError | 29 | status.HTTP_400_BAD_REQUEST | 'bad_request' | Base class for all expected, handled application errors. |
| InvalidCredentialsError | 48 | status.HTTP_401_UNAUTHORIZED | 'invalid_credentials' |  |
| InactiveUserError | 56 | status.HTTP_403_FORBIDDEN | 'inactive_user' |  |
| InvalidTokenError | 64 | status.HTTP_401_UNAUTHORIZED | 'invalid_token' |  |
| NotAuthenticatedError | 72 | status.HTTP_401_UNAUTHORIZED | 'not_authenticated' |  |
| PermissionDeniedError | 80 | status.HTTP_403_FORBIDDEN | 'permission_denied' |  |
| DuplicateEmailError | 88 | status.HTTP_409_CONFLICT | 'duplicate_email' |  |
| UserNotFoundError | 96 | status.HTTP_404_NOT_FOUND | 'user_not_found' |  |
| PatientNotFoundError | 116 | status.HTTP_404_NOT_FOUND | 'patient_not_found' |  |
| DuplicatePatientError | 124 | status.HTTP_409_CONFLICT | 'duplicate_patient' | A patient with the same identity already exists. |
| AmbiguousPatientMatchError | 131 | status.HTTP_409_CONFLICT | 'ambiguous_patient_match' | Identity resolution found more than one plausible existing patient. |
| IntakeSessionNotFoundError | 138 | status.HTTP_404_NOT_FOUND | 'intake_session_not_found' |  |
| InvalidIntakeStateError | 146 | status.HTTP_409_CONFLICT | 'invalid_intake_state' |  |
| DemographicsRequiredError | 151 | status.HTTP_400_BAD_REQUEST | 'demographics_required' | A new-patient intake cannot proceed without required demographics. |
| PreVisitSummaryNotFoundError | 158 | status.HTTP_404_NOT_FOUND | 'pre_visit_summary_not_found' | A pre-visit summary does not exist, or is not visible to this caller. |
| ClinicalProposalNotFoundError | 172 | status.HTTP_404_NOT_FOUND | 'clinical_proposal_not_found' | A clinical proposal does not exist, or is not visible to this caller. |
| InvalidProposalModificationError | 186 | status.HTTP_400_BAD_REQUEST | 'invalid_proposal_modification' | A clinician's modification is outside the proposal contract. |
| EncounterNotFoundError | 198 | status.HTTP_404_NOT_FOUND | 'encounter_not_found' |  |
| IntakeRecordNotFoundError | 206 | status.HTTP_404_NOT_FOUND | 'intake_record_not_found' |  |
| ClinicalDocumentNotFoundError | 214 | status.HTTP_404_NOT_FOUND | 'clinical_document_not_found' |  |
| AppointmentNotFoundError | 222 | status.HTTP_404_NOT_FOUND | 'appointment_not_found' |  |
| InvalidStateTransitionError | 233 | status.HTTP_409_CONFLICT | 'invalid_state_transition' |  |
| ConcurrentModificationError | 241 | status.HTTP_409_CONFLICT | 'concurrent_modification' | Raised when an optimistic-concurrency (version) check fails. |
| AppointmentOverlapError | 259 | status.HTTP_409_CONFLICT | 'appointment_overlap' |  |
| DatabaseConstraintError | 269 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'database_constraint_violation' | A database constraint failed, and it is not an appointment overlap. |
| TransactionRetryableError | 282 | status.HTTP_503_SERVICE_UNAVAILABLE | 'transaction_retryable' | Deadlock, serialization failure, or an already-aborted transaction. |
| DatabaseUnavailableError | 301 | status.HTTP_503_SERVICE_UNAVAILABLE | 'database_unavailable' | The application database cannot serve requests right now. |
| InvalidSchedulingDataError | 311 | status.HTTP_400_BAD_REQUEST | 'invalid_scheduling_data' |  |
| InvalidEncounterReferenceError | 319 | status.HTTP_400_BAD_REQUEST | 'invalid_encounter_reference' |  |
| InvalidUserReferenceError | 327 | status.HTTP_400_BAD_REQUEST | 'invalid_user_reference' | A ``*_by_id`` / ``counsellor_id`` style reference is not a usable user. |
| RejectionReasonRequiredError | 341 | status.HTTP_400_BAD_REQUEST | 'rejection_reason_required' |  |
| IdempotencyKeyReplayInProgressError | 349 | status.HTTP_409_CONFLICT | 'idempotency_key_replay_in_progress' | A concurrent request with the same idempotency key is still in |
| IdempotencyKeyReusedError | 365 | status.HTTP_409_CONFLICT | 'idempotency_key_reused' | The same idempotency key was reused for a different request payload |
| WorkflowNotFoundError | 386 | status.HTTP_404_NOT_FOUND | 'workflow_not_found' |  |
| WorkflowAlreadyExistsError | 394 | status.HTTP_409_CONFLICT | 'workflow_already_exists' | Raised when a workflow is already running/completed for this |
| WorkflowNotResumableError | 406 | status.HTTP_409_CONFLICT | 'workflow_not_resumable' | Raised when a resume is attempted on a workflow that is not |
| WorkflowRejectionReasonRequiredError | 421 | status.HTTP_400_BAD_REQUEST | 'workflow_rejection_reason_required' |  |
| InvalidWorkflowStateError | 431 | status.HTTP_400_BAD_REQUEST | 'invalid_workflow_state' | Raised when required orchestration-state identifiers are missing or |
| WorkflowExecutionError | 444 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'workflow_execution_failed' | Raised when the LangGraph runtime itself fails unexpectedly while |
| WorkflowDraftInvalidError | 457 | status.HTTP_409_CONFLICT | 'workflow_draft_invalid' | Raised when workflow approval is attempted without a real, |
| WorkflowApproveNotAllowedError | 470 | status.HTTP_403_FORBIDDEN | 'workflow_approve_not_allowed' | Only the assigned doctor may approve-and-persist an AI-generated draft. |
| WorkflowRegenerateNotAllowedError | 483 | status.HTTP_403_FORBIDDEN | 'workflow_regenerate_not_allowed' | Only the assigned doctor may request bounded regeneration. |
| WorkflowRegenerationLimitReachedError | 496 | status.HTTP_409_CONFLICT | 'workflow_regeneration_limit_reached' | Raised when reject-to-regenerate is requested after the server-side cap. |
| WorkflowActionNotAllowedError | 515 | status.HTTP_403_FORBIDDEN | 'workflow_action_not_allowed' | Admin and any non-assigned doctor may not execute a clinical action. |
| WorkflowActionApprovalRequiredError | 528 | status.HTTP_409_CONFLICT | 'workflow_action_approval_required' |  |
| WorkflowActionUnsupportedError | 539 | status.HTTP_400_BAD_REQUEST | 'workflow_action_unsupported' |  |
| WorkflowActionValidationError | 547 | status.HTTP_400_BAD_REQUEST | 'workflow_action_invalid' |  |
| WorkflowActionExecutionError | 555 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'workflow_action_execution_failed' |  |
| PatientTaskNotFoundError | 563 | status.HTTP_404_NOT_FOUND | 'patient_task_not_found' |  |
| CommunicationDraftNotFoundError | 571 | status.HTTP_404_NOT_FOUND | 'communication_draft_not_found' |  |
| LlmNotConfiguredError | 582 | status.HTTP_503_SERVICE_UNAVAILABLE | 'llm_not_configured' |  |
| LlmProviderError | 590 | status.HTTP_502_BAD_GATEWAY | 'llm_provider_failed' |  |
| LlmUnavailableError | 598 | status.HTTP_503_SERVICE_UNAVAILABLE | Inherited | A complete provider 503 response; retry only after bounded backoff. |
| LlmFatalProviderError | 609 | status.HTTP_502_BAD_GATEWAY | 'llm_provider_failed' | Non-retryable provider failure (for example HTTP 401/400). |
| LlmTimeoutError | 619 | status.HTTP_504_GATEWAY_TIMEOUT | 'llm_timeout' |  |
| LlmRateLimitError | 627 | status.HTTP_503_SERVICE_UNAVAILABLE | 'llm_rate_limited' |  |
| LlmSchemaError | 637 | status.HTTP_502_BAD_GATEWAY | 'llm_schema_invalid' |  |
| KnowledgeQueryInvalidError | 653 | status.HTTP_400_BAD_REQUEST | 'knowledge_query_invalid' |  |
| KnowledgeBackendUnavailableError | 661 | status.HTTP_503_SERVICE_UNAVAILABLE | 'knowledge_backend_unavailable' |  |
| KnowledgeNotInitializedError | 669 | status.HTTP_503_SERVICE_UNAVAILABLE | 'knowledge_not_initialized' |  |
| KnowledgeEmbeddingError | 680 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'knowledge_embedding_failed' |  |
| KnowledgeIngestionError | 688 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'knowledge_ingestion_failed' |  |
| MedicationRecordNotFoundError | 704 | status.HTTP_404_NOT_FOUND | 'medication_record_not_found' | A medication record does not exist, or is not visible to this caller. |
| InvalidMedicationDataError | 714 | status.HTTP_400_BAD_REQUEST | 'invalid_medication_data' | Medication history data that is syntactically valid but nonsensical. |
| InvalidCounsellingDataError | 724 | status.HTTP_400_BAD_REQUEST | 'invalid_counselling_data' | Counselling data that is syntactically valid but internally inconsistent. |
| PatientFileNotFoundError | 734 | status.HTTP_404_NOT_FOUND | 'patient_file_not_found' | A patient file does not exist, or is not visible to this caller. |
| PatientFileTooLargeError | 744 | status.HTTP_413_REQUEST_ENTITY_TOO_LARGE | 'patient_file_too_large' | The uploaded file exceeds the configured maximum size. |
| UnsupportedFileTypeError | 758 | status.HTTP_400_BAD_REQUEST | 'unsupported_file_type' | The uploaded file's content type is not on the allow-list. |
| FileStorageError | 770 | status.HTTP_500_INTERNAL_SERVER_ERROR | 'file_storage_failed' | The file storage backend could not store or retrieve an object. |
| InvoiceNotFoundError | 785 | status.HTTP_404_NOT_FOUND | 'invoice_not_found' | An invoice does not exist, or is not visible to this caller. |
| InvoiceHasNoLinesError | 795 | status.HTTP_400_BAD_REQUEST | 'invoice_has_no_lines' | An invoice cannot be issued while it has no chargeable lines. |
| InvalidInvoiceDataError | 805 | status.HTTP_400_BAD_REQUEST | 'invalid_invoice_data' | Invoice data that is syntactically valid but internally inconsistent. |
| PaymentAmountInvalidError | 815 | status.HTTP_400_BAD_REQUEST | 'payment_amount_invalid' | A payment is zero/negative, or exceeds the invoice's outstanding balance. |
| InvoiceNotPayableError | 825 | status.HTTP_409_CONFLICT | 'invoice_not_payable' | A payment was posted against an invoice that cannot accept one. |
| CounsellingSessionNotFoundError | 839 | status.HTTP_404_NOT_FOUND | 'counselling_session_not_found' | A counselling session does not exist, or is not visible to this caller. |
