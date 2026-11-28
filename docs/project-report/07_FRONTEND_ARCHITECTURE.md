# Frontend architecture and user experience

## Entry, routing and rendering

`frontend/app/layout.tsx` is the application layout. The App Router derives screens from the page files listed below; login and dashboard layouts lead to role-aware content. Server components fetch authorized data through helpers in `lib/api.ts`, `lib/backend.ts` and `lib/session.ts`. Stateful forms and workflow panels declare `use client`, maintain React state and call same-origin API routes.

## Authentication and session flow

The login proxy accepts email/password JSON and converts it to form-encoded `username`/`password` for the backend OAuth2 password login. On success it stores only the bearer token in an HttpOnly, SameSite=Lax cookie, with Secure enabled in production and a fixed 30-minute max age. Browser code does not receive the token. Server-side `getCurrentUser` asks `/api/v1/users/me` to validate it; it does not independently trust decoded token contents. Cookie lifetime can drift from a customized backend expiry because the login proxy uses a fixed value.

## Transport, forms and usability

The backend helper applies request-class deadlines: read 15 seconds, mutation/upload 240 seconds and download 120 seconds by default, each configurable within a validated bound. The underlying transport keeps its deadline through body reading. Error parsing expects a bounded envelope with `error_code`, `message`, `correlation_id` and optional `details`. Mutation hooks, idempotent submission helpers and upload helpers coordinate retries, pending states and error displays.

The dashboard links patient, encounter, appointment, document-review and intake workflows, with patient detail paths for medication, billing, counselling and files. Role-aware controls improve usability; backend authorization remains authoritative. A UI button's presence does not prove access for all roles. The frontend tests cover workflow/review/transport interactions but are not a full real-browser usability or accessibility certification.

Custom CSS and responsive layout rules are present. Labels, error text and dialogs need per-screen keyboard, focus, contrast and screen-reader review before claiming accessibility compliance. There is no verified push subscription; workflow refresh is request-driven. No browser voice-capture or VLM screen was identified.

## Page and route hierarchy

| Screen route | Source | Rendering | Direct dependencies |
| --- | --- | --- | --- |
| /dashboard/appointments/[appointmentId] | frontend/app/dashboard/appointments/[appointmentId]/page.tsx | Server/default | next/link, next/navigation, @/components/AppointmentStatusActions, @/components/ErrorBanner, @/components/ui/StatusBadge, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/appointments/new | frontend/app/dashboard/appointments/new/page.tsx | Server/default | next/navigation, @/components/AppointmentForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/appointments | frontend/app/dashboard/appointments/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PaginationControls, @/components/ui/StatusBadge, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/documents/[documentId] | frontend/app/dashboard/documents/[documentId]/page.tsx | Server/default | next/link, next/navigation, @/components/ClinicalDocumentWorkspace, @/components/ErrorBanner, @/components/layout/PageHeader, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/documents | frontend/app/dashboard/documents/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/layout/PageHeader, @/components/PaginationControls, @/components/ui/DataTable, @/components/ui/EmptyState, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/patient-names, @/lib/session, @/lib/types |
| /dashboard/encounters/[encounterId]/documents/new | frontend/app/dashboard/encounters/[encounterId]/documents/new/page.tsx | Server/default | next/navigation, @/components/NewClinicalDocumentForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/encounters/[encounterId]/intake/[intakeId]/edit | frontend/app/dashboard/encounters/[encounterId]/intake/[intakeId]/edit/page.tsx | Server/default | next/navigation, @/components/IntakeForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/encounters/[encounterId]/intake/new | frontend/app/dashboard/encounters/[encounterId]/intake/new/page.tsx | Server/default | next/navigation, @/components/IntakeForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/encounters/[encounterId] | frontend/app/dashboard/encounters/[encounterId]/page.tsx | Server/default | next/link, next/navigation, @/components/proposals/ClinicalProposals, @/components/EncounterStatusActions, @/components/ErrorBanner, @/components/layout/PageHeader, @/components/pre-visit/PreVisitCopilot, @/components/ui/Button, @/components/ui/DataTable, @/components/ui/EmptyState, @/components/ui/StatusBadge, @/components/workflow/WorkflowSection, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/encounters/new | frontend/app/dashboard/encounters/new/page.tsx | Server/default | next/navigation, @/components/EncounterForm, @/components/ErrorBanner, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/encounters | frontend/app/dashboard/encounters/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/layout/PageHeader, @/components/PaginationControls, @/components/ui/Button, @/components/ui/DataTable, @/components/ui/EmptyState, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/patient-names, @/lib/session, @/lib/types |
| /dashboard/intake/[sessionId] | frontend/app/dashboard/intake/[sessionId]/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PatientIntakeWorkflow, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/intake | frontend/app/dashboard/intake/page.tsx | Server/default | next/navigation, @/components/IntakeStartForm, @/lib/session |
| /dashboard | frontend/app/dashboard/page.tsx | Server/default | next/link, @/components/layout/PageHeader, @/components/ui/DataTable, @/components/ui/EmptyState, @/components/ui/StatusBadge, @/components/ui/Button, @/lib/api, @/lib/format, @/lib/patient-names, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/billing/[invoiceId] | frontend/app/dashboard/patients/[patientId]/billing/[invoiceId]/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/InvoiceStatusActions, @/components/PatientSectionNav, @/components/RecordPaymentForm, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/billing/new | frontend/app/dashboard/patients/[patientId]/billing/new/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/InvoiceCreateForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/billing | frontend/app/dashboard/patients/[patientId]/billing/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PaginationControls, @/components/PatientSectionNav, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/counselling/[sessionId] | frontend/app/dashboard/patients/[patientId]/counselling/[sessionId]/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PatientSectionNav, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/counselling/new | frontend/app/dashboard/patients/[patientId]/counselling/new/page.tsx | Server/default | next/link, next/navigation, @/components/CounsellingSessionForm, @/components/ErrorBanner, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/counselling | frontend/app/dashboard/patients/[patientId]/counselling/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PaginationControls, @/components/PatientSectionNav, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/edit | frontend/app/dashboard/patients/[patientId]/edit/page.tsx | Server/default | next/navigation, @/components/PatientForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/files | frontend/app/dashboard/patients/[patientId]/files/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PaginationControls, @/components/PatientFileDeleteButton, @/components/PatientFileUploadForm, @/components/PatientSectionNav, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/medications/[recordId] | frontend/app/dashboard/patients/[patientId]/medications/[recordId]/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/MedicationRecordForm, @/components/PatientSectionNav, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/medications/new | frontend/app/dashboard/patients/[patientId]/medications/new/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/MedicationRecordForm, @/lib/api, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId]/medications | frontend/app/dashboard/patients/[patientId]/medications/page.tsx | Server/default | next/link, next/navigation, @/components/ErrorBanner, @/components/PaginationControls, @/components/PatientSectionNav, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/[patientId] | frontend/app/dashboard/patients/[patientId]/page.tsx | Server/default | next/link, next/navigation, @/components/layout/PageHeader, @/components/ErrorBanner, @/components/patient/PatientContextHeader, @/components/PatientSectionNav, @/components/ui/Button, @/components/ui/DataTable, @/components/ui/EmptyState, @/components/ui/StatusBadge, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /dashboard/patients/new | frontend/app/dashboard/patients/new/page.tsx | Server/default | next/navigation, @/components/PatientForm, @/lib/session |
| /dashboard/patients | frontend/app/dashboard/patients/page.tsx | Server/default | next/link, next/navigation, @/components/layout/PageHeader, @/components/ErrorBanner, @/components/PaginationControls, @/components/ui/Button, @/components/ui/DataTable, @/components/ui/EmptyState, @/lib/api, @/lib/format, @/lib/session, @/lib/types |
| /login | frontend/app/login/page.tsx | Client | @/lib/client-transport, @/lib/transport-errors, next/navigation, react |
| / | frontend/app/page.tsx | Server/default | next/navigation, @/lib/session |

## Component and frontend helper inventory

| File | Boundary | Exports | Literal API paths |
| --- | --- | --- | --- |
| frontend/components/AppointmentForm.tsx | Client | AppointmentForm | /api/appointments |
| frontend/components/AppointmentStatusActions.tsx | Client | AppointmentStatusActions | See imports / backend helpers |
| frontend/components/ClinicalDocumentWorkspace.tsx | Client | ClinicalDocumentWorkspace | See imports / backend helpers |
| frontend/components/CounsellingSessionForm.tsx | Client | CounsellingSessionForm | /api/counselling-sessions |
| frontend/components/EncounterForm.tsx | Client | EncounterForm | /api/encounters |
| frontend/components/EncounterStatusActions.tsx | Client | EncounterStatusActions | See imports / backend helpers |
| frontend/components/ErrorBanner.tsx | Server/shared | ErrorBanner | See imports / backend helpers |
| frontend/components/IntakeForm.tsx | Client | IntakeForm | See imports / backend helpers |
| frontend/components/IntakeStartForm.tsx | Client | IntakeStartForm | /api/patient-intake |
| frontend/components/InvoiceCreateForm.tsx | Client | InvoiceCreateForm | /api/invoices |
| frontend/components/InvoiceStatusActions.tsx | Client | InvoiceStatusActions | See imports / backend helpers |
| frontend/components/layout/LogoutButton.tsx | Client | LogoutButton | /api/auth/logout |
| frontend/components/layout/nav.ts | Server/shared | NavItem, NavSection, NAV_SECTIONS, isNavItemActive | See imports / backend helpers |
| frontend/components/layout/PageHeader.tsx | Server/shared | PageHeader | See imports / backend helpers |
| frontend/components/layout/Sidebar.tsx | Client | Sidebar, MobileNav | See imports / backend helpers |
| frontend/components/layout/TopBar.tsx | Server/shared | TopBar | See imports / backend helpers |
| frontend/components/MedicationRecordForm.tsx | Client | MedicationRecordForm | /api/medication-records |
| frontend/components/NewClinicalDocumentForm.tsx | Client | NewClinicalDocumentForm | See imports / backend helpers |
| frontend/components/PaginationControls.tsx | Server/shared | PaginationControls | See imports / backend helpers |
| frontend/components/patient/PatientContextHeader.tsx | Server/shared | PatientContextHeader | See imports / backend helpers |
| frontend/components/PatientFileDeleteButton.tsx | Client | PatientFileDeleteButton | See imports / backend helpers |
| frontend/components/PatientFileUploadForm.tsx | Client | PatientFileUploadForm | See imports / backend helpers |
| frontend/components/PatientForm.tsx | Client | PatientForm | /api/patients |
| frontend/components/PatientHistoryPanel.tsx | Server/shared | PatientHistoryPanel | See imports / backend helpers |
| frontend/components/PatientIdentityPanel.tsx | Client | PatientIdentityPanel | /api/patient-intake/identify |
| frontend/components/PatientIntakeWorkflow.tsx | Client | PatientIntakeWorkflow | See imports / backend helpers |
| frontend/components/PatientSectionNav.tsx | Server/shared | PatientSectionNav | See imports / backend helpers |
| frontend/components/pre-visit/ClinicalContext.tsx | Server/shared | ClinicalContext | See imports / backend helpers |
| frontend/components/pre-visit/PreVisitCopilot.tsx | Client | PreVisitCopilot | /api/pre-visit-summaries |
| frontend/components/pre-visit/SummaryNarrative.tsx | Server/shared | SummaryNarrative | See imports / backend helpers |
| frontend/components/ProgressiveQuestion.tsx | Client | ProgressiveQuestion | See imports / backend helpers |
| frontend/components/proposals/ClinicalProposals.tsx | Client | ClinicalProposals | /api/clinical-proposals |
| frontend/components/proposals/DecisionDialog.tsx | Server/shared | DecisionMode, DecisionDialog | See imports / backend helpers |
| frontend/components/proposals/DecisionHistory.tsx | Server/shared | DecisionHistory | See imports / backend helpers |
| frontend/components/proposals/ProposalCard.tsx | Server/shared | ProposalCard | See imports / backend helpers |
| frontend/components/proposals/ProposalDecisionControls.tsx | Server/shared | ProposalDecisionControls | See imports / backend helpers |
| frontend/components/RecordPaymentForm.tsx | Client | RecordPaymentForm | See imports / backend helpers |
| frontend/components/SymptomIntakeForm.tsx | Client | SymptomIntakeForm | See imports / backend helpers |
| frontend/components/ui/Button.tsx | Client | ButtonVariant, ButtonSize, ButtonProps, buttonClasses, Button | See imports / backend helpers |
| frontend/components/ui/DataTable.tsx | Server/shared | DataTableColumn, DataTable | See imports / backend helpers |
| frontend/components/ui/EmptyState.tsx | Server/shared | EmptyState | See imports / backend helpers |
| frontend/components/ui/StatusBadge.tsx | Server/shared | StatusTone, StatusBadge | See imports / backend helpers |
| frontend/components/workflow/WorkflowActionPanel.tsx | Client | WorkflowActionPanel | See imports / backend helpers |
| frontend/components/workflow/WorkflowReviewActions.tsx | Client | WorkflowReviewActions | See imports / backend helpers |
| frontend/components/workflow/WorkflowSection.tsx | Server/shared | WorkflowSection | See imports / backend helpers |
| frontend/components/workflow/WorkflowStartButton.tsx | Client | WorkflowStartButton | /api/workflows |
| frontend/lib/api-proxy.ts | Server/shared | quotaResponseHeaders, transportFailureResponse, proxyMutation, proxyQuery, proxyUpload, proxyBinaryGet | See imports / backend helpers |
| frontend/lib/api.ts | Server/shared | ApiResult, apiGet | See imports / backend helpers |
| frontend/lib/backend.ts | Server/shared | RequestClass, backendFetch, readBackendJson | See imports / backend helpers |
| frontend/lib/client-transport.ts | Client | clientFetch | See imports / backend helpers |
| frontend/lib/constants.ts | Server/shared | SESSION_COOKIE_NAME, PROTECTED_ROUTE_PREFIXES | See imports / backend helpers |
| frontend/lib/cx.ts | Server/shared | cx | See imports / backend helpers |
| frontend/lib/format.ts | Server/shared | formatFileSize, formatDate, formatDateTime, formatAge | See imports / backend helpers |
| frontend/lib/idempotency-key.ts | Server/shared | newIdempotencyKey | See imports / backend helpers |
| frontend/lib/idempotent-submission.ts | Server/shared | SubmissionFailure, SubmissionResult, FailureDisposition, SubmissionIdentity, UploadHashingUnavailableError, DEFAULT_UNRESOLVED_LIMIT, AMBIGUOUS_TRANSPORT_MESSAGE, AMBIGUOUS_RESPONSE_MESSAGE, UPLOAD_HASHING_UNAVAILABLE_MESSAGE, UNRESOLVED_LIMIT_MESSAGE, UNREADABLE_PAYLOAD_MESSAGE, dispositionForStatus, jsonSubmissionFingerprint, uploadSubmissionIdentity, IdempotentSubmitter | See imports / backend helpers |
| frontend/lib/intake-steps.ts | Server/shared | INTAKE_STEP_LABELS, IntakeStep, INTAKE_STEP_BY_STATUS, intakeStepNumber, isTerminalStatus | See imports / backend helpers |
| frontend/lib/money.ts | Server/shared | billingPolicy, supportedCurrencies, currencyExponent, parseMinorUnits, parseBillingAmount, formatMoney | See imports / backend helpers |
| frontend/lib/patient-names.ts | Server/shared | patientDisplayName, resolvePatientNames | See imports / backend helpers |
| frontend/lib/pre-visit.ts | Server/shared | GENERATION_STATUS_LABEL, GAP_STATUS_LABEL, VERDICT_LABEL, VERDICT_REASON_LABEL, isSupported, claimEpistemicLabel, hasTruncatedEvidence, describeClaimSource, describeBounds, formatDate, formatDateTime, COPILOT_SECTIONS | See imports / backend helpers |
| frontend/lib/proposals.ts | Server/shared | PROPOSAL_STATUS_LABEL, PROPOSAL_KIND_LABEL, DECISION_LABEL, isTerminalStatus, isDecided, isSafeModificationText, trimOrNull, sortByCreatedAt | See imports / backend helpers |
| frontend/lib/protected-proxy.ts | Server/shared | proxyProtectedGet | See imports / backend helpers |
| frontend/lib/request-transport.ts | Server/shared | boundedFetch | See imports / backend helpers |
| frontend/lib/session.ts | Server/shared | UserRole, CurrentUser, getSessionToken, getCurrentUser | /api/v1/users/me |
| frontend/lib/transport-errors.ts | Server/shared | TransportFailure, BackendTransportError, isProxyTransportFailure | See imports / backend helpers |
| frontend/lib/types.ts | Server/shared | Page, ApiErrorBody, Sex, Patient, EncounterStatus, Encounter, IntakeValidationStatus, IntakeRecord, ClinicalDocumentType, ClinicalDocumentStatus, ClinicalDocument, AppointmentStatus, Appointment, AuditOutcome, AuditEvent, UserRoleValue, UserSummary, WorkflowStatus, DocumentationSection, DocumentationDraft, KnowledgePassage, KnowledgeEvidence, HumanReviewRequest, Workflow, DocumentRevision, ReviewDecision, PatientMatchStatus, PatientIdentity, PatientMatchCandidate, PatientMatchResult, Demographics, SymptomReport, SymptomIntake, IntakeSessionStatus, IntakeQuestion, IntakeAnswer, IntakeDeclineReason, IntakeDecline, IntakeState, DemographicsReview, IntakeStateView, HistoricalFactStatus, HistoricalFactSourceKind, HistoricalFact, HistoryDocument, PatientHistoryItem, PatientDemographicsSummary, PatientHistory, InformationGapStatus, InformationGapOrigin, InformationGap, ClaimSource, ClaimedFactField, FactVerdict, VerdictReason, SummaryClaim, SummaryConflict, HistoryBounds, GenerationStatus, FieldProvenance, PreVisitSummarySection, PreVisitSummaryPayload, PreVisitSummary, PreVisitSummaryRequest, ProposalKind, ProposalStatus, ProposalProvenance, ClinicalProposal, ProposalDecision, ProposalDecisionRequest, ProposalDecisionResponse, ClinicalProposalGenerateRequest, ProposalGenerationResult, MedicationStatus, MedicationRecord, PatientFileCategory, PatientFile, InvoiceStatus, PaymentMethod, Invoice, InvoiceLine, Payment, InvoiceLineInput, CounsellingCategory, CounsellingFormat, CounsellingOutcome, CounsellingSession | See imports / backend helpers |
| frontend/lib/use-json-mutation.ts | Client | useJsonMutation | See imports / backend helpers |
| frontend/lib/use-upload-mutation.ts | Client | useUploadMutation | See imports / backend helpers |

## Browser-facing proxy endpoints

Proxy paths preserve the session boundary; they do not represent extra independent clinical business rules. Not every backend route has a matching browser proxy: some backend capabilities are used by server-side fetches or remain API-only.

| Proxy path | Methods/exports | Dependencies | Source |
| --- | --- | --- | --- |
| /api/appointments/[appointmentId]/status | PATCH | next/server, @/lib/api-proxy | frontend/app/api/appointments/[appointmentId]/status/route.ts |
| /api/appointments | POST | next/server, @/lib/api-proxy | frontend/app/api/appointments/route.ts |
| /api/auth/login | POST | next/server, @/lib/backend, @/lib/constants, @/lib/transport-errors, @/lib/api-proxy | frontend/app/api/auth/login/route.ts |
| /api/auth/logout | POST | next/server, @/lib/constants | frontend/app/api/auth/logout/route.ts |
| /api/clinical-documents/[documentId]/finalize | POST | next/server, @/lib/api-proxy | frontend/app/api/clinical-documents/[documentId]/finalize/route.ts |
| /api/clinical-documents/[documentId]/reject | POST | next/server, @/lib/api-proxy | frontend/app/api/clinical-documents/[documentId]/reject/route.ts |
| /api/clinical-documents/[documentId]/reopen | POST | next/server, @/lib/api-proxy | frontend/app/api/clinical-documents/[documentId]/reopen/route.ts |
| /api/clinical-documents/[documentId] | PATCH | next/server, @/lib/api-proxy | frontend/app/api/clinical-documents/[documentId]/route.ts |
| /api/clinical-documents/[documentId]/submit | POST | next/server, @/lib/api-proxy | frontend/app/api/clinical-documents/[documentId]/submit/route.ts |
| /api/clinical-proposals/[proposalId]/decision | POST | next/server, @/lib/api-proxy | frontend/app/api/clinical-proposals/[proposalId]/decision/route.ts |
| /api/clinical-proposals/[proposalId]/decisions | GET | next/server, @/lib/api-proxy | frontend/app/api/clinical-proposals/[proposalId]/decisions/route.ts |
| /api/clinical-proposals/[proposalId] | GET | next/server, @/lib/api-proxy | frontend/app/api/clinical-proposals/[proposalId]/route.ts |
| /api/clinical-proposals | POST, GET | next/server, @/lib/api-proxy | frontend/app/api/clinical-proposals/route.ts |
| /api/counselling-sessions/[sessionId] | PATCH | next/server, @/lib/api-proxy | frontend/app/api/counselling-sessions/[sessionId]/route.ts |
| /api/counselling-sessions | POST | next/server, @/lib/api-proxy | frontend/app/api/counselling-sessions/route.ts |
| /api/encounters/[encounterId]/clinical-documents | POST | next/server, @/lib/api-proxy | frontend/app/api/encounters/[encounterId]/clinical-documents/route.ts |
| /api/encounters/[encounterId]/intake-records/[intakeId] | PATCH | next/server, @/lib/api-proxy | frontend/app/api/encounters/[encounterId]/intake-records/[intakeId]/route.ts |
| /api/encounters/[encounterId]/intake-records | POST | next/server, @/lib/api-proxy | frontend/app/api/encounters/[encounterId]/intake-records/route.ts |
| /api/encounters/[encounterId]/status | PATCH | next/server, @/lib/api-proxy | frontend/app/api/encounters/[encounterId]/status/route.ts |
| /api/encounters | POST | next/server, @/lib/api-proxy | frontend/app/api/encounters/route.ts |
| /api/invoices/[invoiceId]/issue | POST | next/server, @/lib/api-proxy | frontend/app/api/invoices/[invoiceId]/issue/route.ts |
| /api/invoices/[invoiceId]/payments | POST | next/server, @/lib/api-proxy | frontend/app/api/invoices/[invoiceId]/payments/route.ts |
| /api/invoices/[invoiceId]/void | POST | next/server, @/lib/api-proxy | frontend/app/api/invoices/[invoiceId]/void/route.ts |
| /api/invoices | POST | next/server, @/lib/api-proxy | frontend/app/api/invoices/route.ts |
| /api/medication-records/[recordId] | PATCH | next/server, @/lib/api-proxy | frontend/app/api/medication-records/[recordId]/route.ts |
| /api/medication-records | POST | next/server, @/lib/api-proxy | frontend/app/api/medication-records/route.ts |
| /api/patient-files/[fileId]/content | GET | next/server, @/lib/api-proxy | frontend/app/api/patient-files/[fileId]/content/route.ts |
| /api/patient-files/[fileId] | DELETE | next/server, @/lib/api-proxy | frontend/app/api/patient-files/[fileId]/route.ts |
| /api/patient-intake/[sessionId]/abandon | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/abandon/route.ts |
| /api/patient-intake/[sessionId]/answers | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/answers/route.ts |
| /api/patient-intake/[sessionId]/complete | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/complete/route.ts |
| /api/patient-intake/[sessionId]/decline | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/decline/route.ts |
| /api/patient-intake/[sessionId]/demographics | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/demographics/route.ts |
| /api/patient-intake/[sessionId]/history | GET | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/history/route.ts |
| /api/patient-intake/[sessionId]/next-question | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/next-question/route.ts |
| /api/patient-intake/[sessionId] | GET | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/route.ts |
| /api/patient-intake/[sessionId]/symptoms | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/symptoms/route.ts |
| /api/patient-intake/[sessionId]/transfer-to-encounter | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/[sessionId]/transfer-to-encounter/route.ts |
| /api/patient-intake/identify | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/identify/route.ts |
| /api/patient-intake | POST | next/server, @/lib/api-proxy | frontend/app/api/patient-intake/route.ts |
| /api/patients/[patientId]/files | POST | next/server, @/lib/api-proxy | frontend/app/api/patients/[patientId]/files/route.ts |
| /api/patients/[patientId] | PATCH | next/server, @/lib/api-proxy | frontend/app/api/patients/[patientId]/route.ts |
| /api/patients | POST | next/server, @/lib/api-proxy | frontend/app/api/patients/route.ts |
| /api/pre-visit-summaries/[summaryId] | GET | next/server, @/lib/api-proxy | frontend/app/api/pre-visit-summaries/[summaryId]/route.ts |
| /api/pre-visit-summaries | POST, GET | next/server, @/lib/api-proxy, nonexistent | frontend/app/api/pre-visit-summaries/route.ts |
| /api/protected/admin | GET | next/server, @/lib/protected-proxy | frontend/app/api/protected/admin/route.ts |
| /api/protected/doctor | GET | next/server, @/lib/protected-proxy | frontend/app/api/protected/doctor/route.ts |
| /api/workflows/[workflowId]/actions | GET, POST | next/server, @/lib/api-proxy | frontend/app/api/workflows/[workflowId]/actions/route.ts |
| /api/workflows/[workflowId]/resume | POST | next/server, @/lib/api-proxy | frontend/app/api/workflows/[workflowId]/resume/route.ts |
| /api/workflows | POST | next/server, @/lib/api-proxy | frontend/app/api/workflows/route.ts |
