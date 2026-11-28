/**
 * Compile-time API contract checks (AUD-031).
 *
 * The UI reads backend responses through the hand-written types in
 * `lib/types.ts`. This file proves, with `tsc --noEmit` only (it emits no code),
 * that each of them still matches the backend's OpenAPI document as generated
 * into `lib/api-schema.d.ts` by `npm run contract:generate`.
 *
 * For every checked type:
 * - every field the UI declares exists in the backend schema;
 * - whatever the backend may send in that field is accepted by the UI type;
 * - for scalar and enum fields the UI type is not wider either, so the UI's
 *   vocabularies (statuses, categories, verdicts) are exactly the backend's;
 * - request bodies the UI builds are accepted by the backend's request schema.
 *
 * Response fields are compared as always present: FastAPI serializes every
 * declared field, defaults included, so a schema default never makes a field
 * absent on the wire. Backend fields the UI does not declare are not required
 * here: the UI cannot read them without first adding them to `lib/types.ts`.
 *
 * A failing check names the offending field or enum value, e.g.
 * `Type '"status"' does not satisfy the constraint 'never'`.
 */

import type { components, paths } from "./api-schema";
import type { CurrentUser } from "./session";
import type * as UI from "./types";

type Schemas = components["schemas"];

/* --- Comparison helpers ------------------------------------------------- */

/** A response as received: every declared field present, recursively. */
type Wire<T> = T extends object ? { [K in keyof T]-?: Wire<T[K]> } : T;

type Assignable<From, To> = [From] extends [To] ? true : false;

/** Objects are compared one way here; each nested type has its own check. */
type ContainsObject<T> = [Extract<T, object>] extends [never] ? false : true;

type FieldAgrees<Ui, Api> =
  Assignable<Api, Ui> extends true
    ? ContainsObject<Ui> extends true
      ? true
      : Assignable<Ui, Api>
    : false;

/** UI fields that are missing from the backend schema or disagree with it. */
type Mismatched<Ui, Api, Narrowed extends keyof Ui = never> = {
  [K in keyof Ui]-?: K extends keyof Api
    ? K extends Narrowed
      ? Assignable<Exclude<Ui[K], undefined>, Wire<Api>[K]> extends true
        ? never
        : K
      : FieldAgrees<Exclude<Ui[K], undefined>, Wire<Api>[K]> extends true
        ? never
        : K
    : K;
}[keyof Ui];

/** `true`, or the offending fields / values spelled out in the compile error. */
type Verdict<Offenders> = [Offenders] extends [never] ? true : { mismatched: Offenders };

/** Fails to compile unless the verdict is `true`. */
type Check<T extends true> = T;

/** A response type agrees with its backend schema (see the file header). */
type Agrees<Ui, Api, Narrowed extends keyof Ui = never> = Verdict<Mismatched<Ui, Api, Narrowed>>;

/** Two string unions hold exactly the same values. */
type SameValues<Ui, Api> = Verdict<Exclude<Ui, Api> | Exclude<Api, Ui>>;

type RequiredKeys<T> = { [K in keyof T]-?: object extends Pick<T, K> ? never : K }[keyof T];

/**
 * A body the UI sends is accepted by the backend's request schema: every field
 * is known and of an accepted type, and every required field is always sent.
 */
type Accepted<Ui, Api> = Verdict<
  | {
      [K in keyof Ui]-?: K extends keyof Api ? (Assignable<Ui[K], Api[K]> extends true ? never : K) : K;
    }[keyof Ui]
  | Exclude<RequiredKeys<Api>, RequiredKeys<Ui>>
>;

/** Type equality, for asserting which schema an endpoint returns. */
type Same<A, B> =
  (<T>() => T extends A ? 1 : 2) extends <T>() => T extends B ? 1 : 2 ? true : false;

type HttpMethod = "get" | "post" | "put" | "patch" | "delete";

/** The JSON body of an operation's success (200/201) response. */
type ResponseBody<P extends keyof paths, M extends HttpMethod> =
  NonNullable<paths[P][M]> extends { responses: infer R }
    ? {
        [S in keyof R]: S extends 200 | 201
          ? R[S] extends { content: { "application/json": infer B } }
            ? B
            : never
          : never;
      }[keyof R]
    : never;

/** The JSON request body an operation accepts. */
type RequestBody<P extends keyof paths, M extends HttpMethod> =
  NonNullable<paths[P][M]> extends { requestBody?: infer B }
    ? NonNullable<B> extends { content: { "application/json": infer J } }
      ? J
      : never
    : never;

/** An endpoint the UI calls returns exactly this schema. */
type Returns<P extends keyof paths, M extends HttpMethod, Api> =
  Same<ResponseBody<P, M>, Api> extends true ? true : { endpoint: P; returns: ResponseBody<P, M> };

/* --- The checks ---------------------------------------------------------- */

export interface ContractChecks {
  // Envelopes
  page: Check<Agrees<UI.Page<unknown>, Schemas["Page_PatientPublic_"]>>;
  apiError: Check<Agrees<UI.ApiErrorBody, Schemas["ErrorResponse"]>>;

  // Core records
  patient: Check<Agrees<UI.Patient, Schemas["PatientPublic"]>>;
  encounter: Check<Agrees<UI.Encounter, Schemas["EncounterPublic"]>>;
  encounterStatus: Check<SameValues<UI.EncounterStatus, Schemas["EncounterStatus"]>>;
  appointment: Check<Agrees<UI.Appointment, Schemas["AppointmentPublic"]>>;
  appointmentStatus: Check<SameValues<UI.AppointmentStatus, Schemas["AppointmentStatus"]>>;
  intakeRecord: Check<Agrees<UI.IntakeRecord, Schemas["IntakeRecordPublic"]>>;
  intakeValidationStatus: Check<SameValues<UI.IntakeValidationStatus, Schemas["IntakeValidationStatus"]>>;
  clinicalDocument: Check<Agrees<UI.ClinicalDocument, Schemas["ClinicalDocumentPublic"]>>;
  clinicalDocumentType: Check<SameValues<UI.ClinicalDocumentType, Schemas["ClinicalDocumentType"]>>;
  clinicalDocumentStatus: Check<SameValues<UI.ClinicalDocumentStatus, Schemas["ClinicalDocumentStatus"]>>;
  auditEvent: Check<Agrees<UI.AuditEvent, Schemas["AuditEventPublic"]>>;
  auditOutcome: Check<SameValues<UI.AuditOutcome, Schemas["AuditOutcome"]>>;
  userSummary: Check<Agrees<UI.UserSummary, Schemas["UserPublic"]>>;
  currentUser: Check<Agrees<CurrentUser, Schemas["UserPublic"]>>;
  patientName: Check<Agrees<Pick<UI.Patient, "id" | "first_name" | "last_name">, Schemas["PatientName"]>>;
  userRole: Check<SameValues<UI.UserRoleValue, Schemas["UserRole"]>>;

  // Orchestration workflows
  workflow: Check<Agrees<UI.Workflow, Schemas["WorkflowPublic"]>>;
  workflowStatus: Check<SameValues<UI.WorkflowStatus, Schemas["WorkflowStatus"]>>;
  humanReviewRequest: Check<Agrees<UI.HumanReviewRequest, Schemas["HumanReviewRequestPublic"]>>;
  documentationDraft: Check<Agrees<UI.DocumentationDraft, Schemas["DocumentationDraftPublic"]>>;
  documentationSection: Check<Agrees<UI.DocumentationSection, Schemas["DocumentationSectionPublic"]>>;
  knowledgeEvidence: Check<Agrees<UI.KnowledgeEvidence, Schemas["KnowledgeEvidencePublic"]>>;
  knowledgePassage: Check<Agrees<UI.KnowledgePassage, Schemas["KnowledgePassagePublic"]>>;
  documentRevision: Check<Agrees<UI.DocumentRevision, Schemas["DocumentRevisionPublic"]>>;
  reviewDecision: Check<SameValues<UI.ReviewDecision, Schemas["ReviewDecision"]>>;

  // Knowledge search
  knowledgeRetrieveResponse: Check<Agrees<UI.KnowledgeRetrieveResponse, Schemas["KnowledgeRetrieveResponse"]>>;
  rankedKnowledgePassage: Check<Agrees<UI.RankedKnowledgePassage, Schemas["RankedPassagePublic"]>>;
  knowledgeRetrievalMetadata: Check<Agrees<UI.KnowledgeRetrievalMetadata, Schemas["RetrievalMetadataPublic"]>>;

  // Patient intake
  intakeStateView: Check<Agrees<UI.IntakeStateView, Schemas["IntakeStateView"]>>;
  intakeState: Check<Agrees<UI.IntakeState, Schemas["IntakeState"]>>;
  intakeCompletionStatus: Check<SameValues<UI.IntakeState["completion_status"], Schemas["IntakeCompletionStatus"]>>;
  intakeQuestion: Check<Agrees<UI.IntakeQuestion, Schemas["IntakeQuestion"]>>;
  intakeAnswer: Check<Agrees<UI.IntakeAnswer, Schemas["IntakeAnswer"]>>;
  intakeDecline: Check<Agrees<UI.IntakeDecline, Schemas["IntakeDecline"]>>;
  intakePrefill: Check<Agrees<UI.IntakePrefill, Schemas["IntakePrefill"]>>;
  demographicsReview: Check<Agrees<UI.DemographicsReview, Schemas["DemographicsReview"]>>;
  demographics: Check<Agrees<UI.Demographics, Schemas["Demographics"]>>;
  symptomIntake: Check<Agrees<UI.SymptomIntake, Schemas["SymptomIntake"]>>;
  symptomReport: Check<Agrees<UI.SymptomReport, Schemas["SymptomReport"]>>;
  patientIdentity: Check<Agrees<UI.PatientIdentity, Schemas["PatientIdentity"]>>;
  patientMatchResult: Check<Agrees<UI.PatientMatchResult, Schemas["PatientMatchResult"]>>;
  patientMatchStatus: Check<SameValues<UI.PatientMatchStatus, Schemas["PatientMatchStatus"]>>;
  patientMatchCandidate: Check<Agrees<UI.PatientMatchCandidate, Schemas["PatientMatchCandidate"]>>;

  // Patient history
  patientHistory: Check<Agrees<UI.PatientHistory, Schemas["PatientHistory"]>>;
  patientHistoryItem: Check<Agrees<UI.PatientHistoryItem, Schemas["PatientHistoryItem"]>>;
  patientDemographicsSummary: Check<
    Agrees<UI.PatientDemographicsSummary, Schemas["PatientDemographicsSummary"]>
  >;
  historicalFact: Check<Agrees<UI.HistoricalFact, Schemas["HistoricalFact"]>>;
  historicalFactStatus: Check<SameValues<UI.HistoricalFactStatus, Schemas["HistoricalFactStatus"]>>;
  historicalFactSourceKind: Check<SameValues<UI.HistoricalFactSourceKind, Schemas["HistoricalFactSourceKind"]>>;
  historyDocument: Check<Agrees<UI.HistoryDocument, Schemas["HistoryDocument"]>>;

  // Pre-visit summary
  preVisitSummary: Check<Agrees<UI.PreVisitSummary, Schemas["PreVisitSummary"]>>;
  preVisitSummaryPayload: Check<Agrees<UI.PreVisitSummaryPayload, Schemas["PreVisitSummaryPayload"]>>;
  preVisitSummarySection: Check<Agrees<UI.PreVisitSummarySection, Schemas["PreVisitSummarySection"]>>;
  summaryClaim: Check<Agrees<UI.SummaryClaim, Schemas["SummaryClaim"]>>;
  summaryConflict: Check<Agrees<UI.SummaryConflict, Schemas["SummaryConflict"]>>;
  claimSource: Check<Agrees<UI.ClaimSource, Schemas["ClaimSource"]>>;
  informationGap: Check<Agrees<UI.InformationGap, Schemas["InformationGap"]>>;
  historyBounds: Check<Agrees<UI.HistoryBounds, Schemas["HistoryBounds"]>>;
  claimedFactField: Check<SameValues<UI.ClaimedFactField, Schemas["ClaimedFactField"]>>;
  factVerdict: Check<SameValues<UI.FactVerdict, Schemas["FactVerdict"]>>;
  verdictReason: Check<SameValues<UI.VerdictReason, Schemas["VerdictReason"]>>;
  generationStatus: Check<SameValues<UI.GenerationStatus, Schemas["GenerationStatus"]>>;
  fieldProvenance: Check<SameValues<UI.FieldProvenance, Schemas["FieldProvenance"]>>;
  informationGapStatus: Check<SameValues<UI.InformationGapStatus, Schemas["InformationGapStatus"]>>;
  informationGapOrigin: Check<SameValues<UI.InformationGapOrigin, Schemas["InformationGapOrigin"]>>;
  preVisitSummaryRequest: Check<Accepted<UI.PreVisitSummaryRequest, Schemas["PreVisitSummaryRequest"]>>;

  // Clinical proposals
  clinicalProposal: Check<Agrees<UI.ClinicalProposal, Schemas["ClinicalProposal"]>>;
  proposalDecision: Check<Agrees<UI.ProposalDecision, Schemas["ProposalDecision"]>>;
  proposalDecisionResponse: Check<Agrees<UI.ProposalDecisionResponse, Schemas["ProposalDecisionResponse"]>>;
  proposalProvenance: Check<Agrees<UI.ProposalProvenance, Schemas["ProposalProvenance"]>>;
  proposalKind: Check<SameValues<UI.ProposalKind, Schemas["ProposalKind"]>>;
  proposalStatus: Check<SameValues<UI.ProposalStatus, Schemas["ProposalStatus"]>>;
  proposalDecisionRequest: Check<Accepted<UI.ProposalDecisionRequest, Schemas["ProposalDecisionRequest"]>>;
  proposalGenerateRequest: Check<Accepted<UI.ClinicalProposalGenerateRequest, Schemas["ClinicalProposalGenerateRequest"]>>;

  // Patient record extensions
  medicationRecord: Check<Agrees<UI.MedicationRecord, Schemas["MedicationRecordPublic"]>>;
  medicationStatus: Check<SameValues<UI.MedicationStatus, Schemas["MedicationStatus"]>>;
  patientFile: Check<Agrees<UI.PatientFile, Schemas["PatientFilePublic"]>>;
  patientFileCategory: Check<SameValues<UI.PatientFileCategory, Schemas["PatientFileCategory"]>>;
  counsellingSession: Check<Agrees<UI.CounsellingSession, Schemas["CounsellingSessionPublic"]>>;
  counsellingCategory: Check<SameValues<UI.CounsellingCategory, Schemas["CounsellingCategory"]>>;
  counsellingFormat: Check<SameValues<UI.CounsellingFormat, Schemas["CounsellingFormat"]>>;
  counsellingOutcome: Check<SameValues<UI.CounsellingOutcome, Schemas["CounsellingOutcome"]>>;

  // Billing
  invoice: Check<Agrees<UI.Invoice, Schemas["InvoicePublic"]>>;
  invoiceStatus: Check<SameValues<UI.InvoiceStatus, Schemas["InvoiceStatus"]>>;
  invoiceLine: Check<Agrees<UI.InvoiceLine, Schemas["InvoiceLinePublic"]>>;
  payment: Check<Agrees<UI.Payment, Schemas["PaymentPublic"]>>;
  paymentMethod: Check<SameValues<UI.PaymentMethod, Schemas["PaymentMethod"]>>;
  invoiceLineInput: Check<Accepted<UI.InvoiceLineInput, Schemas["InvoiceLineCreate"]>>;

  // The endpoints the UI reads these types from still return those schemas.
  patientEndpoint: Check<Returns<"/api/v1/patients/{patient_id}", "get", Schemas["PatientPublic"]>>;
  patientListEndpoint: Check<Returns<"/api/v1/patients", "get", Schemas["Page_PatientPublic_"]>>;
  encounterEndpoint: Check<Returns<"/api/v1/encounters/{encounter_id}", "get", Schemas["EncounterPublic"]>>;
  encounterListEndpoint: Check<Returns<"/api/v1/encounters", "get", Schemas["Page_EncounterPublic_"]>>;
  appointmentEndpoint: Check<Returns<"/api/v1/appointments/{appointment_id}", "get", Schemas["AppointmentPublic"]>>;
  appointmentListEndpoint: Check<Returns<"/api/v1/appointments", "get", Schemas["Page_AppointmentPublic_"]>>;
  userListEndpoint: Check<Returns<"/api/v1/users", "get", Schemas["Page_UserPublic_"]>>;
  invoiceEndpoint: Check<Returns<"/api/v1/invoices/{invoice_id}", "get", Schemas["InvoicePublic"]>>;
  workflowEndpoint: Check<Returns<"/api/v1/workflows/{workflow_id}", "get", Schemas["WorkflowPublic"]>>;
  intakeSessionEndpoint: Check<Returns<"/api/v1/patient-intake/{session_id}", "get", Schemas["IntakeStateView"]>>;
  intakeHistoryEndpoint: Check<Returns<"/api/v1/patient-intake/{session_id}/history", "get", Schemas["PatientHistory"]>>;
  currentUserEndpoint: Check<Returns<"/api/v1/users/me", "get", Schemas["UserPublic"]>>;
  patientNamesEndpoint: Check<Returns<"/api/v1/patients/names", "get", Schemas["PatientNameList"]>>;
  intakeRecordListEndpoint: Check<
    Returns<"/api/v1/encounters/{encounter_id}/intake-records", "get", Schemas["Page_IntakeRecordPublic_"]>
  >;
  clinicalDocumentEndpoint: Check<
    Returns<"/api/v1/clinical-documents/{document_id}", "get", Schemas["ClinicalDocumentPublic"]>
  >;
  medicationRecordEndpoint: Check<
    Returns<"/api/v1/medication-records/{record_id}", "get", Schemas["MedicationRecordPublic"]>
  >;
  counsellingSessionEndpoint: Check<
    Returns<"/api/v1/counselling-sessions/{session_id}", "get", Schemas["CounsellingSessionPublic"]>
  >;
  invoiceListEndpoint: Check<Returns<"/api/v1/invoices", "get", Schemas["Page_InvoicePublic_"]>>;
  invoiceLinesEndpoint: Check<Returns<"/api/v1/invoices/{invoice_id}/lines", "get", Schemas["Page_InvoiceLinePublic_"]>>;
  paymentListEndpoint: Check<Returns<"/api/v1/invoices/{invoice_id}/payments", "get", Schemas["Page_PaymentPublic_"]>>;
  encounterWorkflowEndpoint: Check<Returns<"/api/v1/encounters/{encounter_id}/workflow", "get", Schemas["WorkflowPublic"]>>;
  knowledgeRetrieveEndpoint: Check<Returns<"/api/v1/knowledge/retrieve", "post", Schemas["KnowledgeRetrieveResponse"]>>;
  preVisitSummaryEndpoint: Check<
    Returns<"/api/v1/pre-visit-summaries/{summary_id}", "get", Schemas["PreVisitSummary"]>
  >;
}

/** Keeps `RequestBody` honest for the request schemas checked above. */
export interface RequestSchemaBindings {
  invoiceCreate: Check<Same<RequestBody<"/api/v1/invoices", "post">, Schemas["InvoiceCreate"]>>;
  preVisitSummaryRequest: Check<
    Same<RequestBody<"/api/v1/pre-visit-summaries", "post">, Schemas["PreVisitSummaryRequest"]>
  >;
}
