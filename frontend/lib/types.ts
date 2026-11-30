/**
 * TypeScript mirrors of the backend's Pydantic Phase 2 response schemas
 * (see `backend/app/schemas/*.py`). Kept as plain interfaces — the
 * backend remains the single source of truth for validation; these types
 * exist only so the frontend gets compile-time checking against the
 * shapes it actually receives.
 */

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiErrorBody {
  error_code: string;
  message: string;
  correlation_id: string;
  details?: unknown;
}

export type Sex = "male" | "female" | "other" | "unspecified";

export interface Patient {
  id: string;
  /** Optimistic-concurrency version; edits must send it back (AUD-050). */
  version: number;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  sex: Sex;
  phone_number: string;
  email: string | null;
  address: string | null;
  created_at: string;
  updated_at: string;
}

export type EncounterStatus = "scheduled" | "in_progress" | "completed" | "cancelled";

export interface Encounter {
  id: string;
  patient_id: string;
  assigned_doctor_id: string;
  status: EncounterStatus;
  reason: string;
  created_at: string;
  updated_at: string;
}

export type IntakeValidationStatus = "complete" | "incomplete";

export interface IntakeRecord {
  id: string;
  /** Optimistic-concurrency version; edits must send it back (AUD-050). */
  version: number;
  encounter_id: string;
  structured_fields: Record<string, unknown>;
  validation_status: IntakeValidationStatus;
  recorded_by_id: string;
  created_at: string;
  updated_at: string;
}

export type ClinicalDocumentType = "soap_note" | "consultation_summary" | "referral_letter";
export type ClinicalDocumentStatus = "drafted" | "pending_review" | "finalized" | "rejected";

export interface ClinicalDocument {
  id: string;
  encounter_id: string;
  document_type: ClinicalDocumentType;
  status: ClinicalDocumentStatus;
  content: string;
  version: number;
  rejection_reason: string | null;
  authored_by_id: string;
  reviewed_by_id: string | null;
  created_at: string;
  updated_at: string;
}

export type AppointmentStatus = "scheduled" | "completed" | "cancelled";

export interface Appointment {
  id: string;
  patient_id: string;
  doctor_id: string;
  encounter_id: string | null;
  scheduled_start: string;
  scheduled_end: string;
  status: AppointmentStatus;
  reason: string;
  created_at: string;
  updated_at: string;
}

export type AuditOutcome = "success" | "failure";

export interface AuditEvent {
  id: string;
  actor_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  outcome: AuditOutcome;
  event_metadata: Record<string, unknown>;
  created_at: string;
}

export type UserRoleValue = "doctor" | "admin";

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  role: UserRoleValue;
  is_active: boolean;
  created_at: string;
}

/* --- Orchestration workflows (LangGraph, Phases 3–6) ---------------------- */

/** Orchestration status — a separate vocabulary from ClinicalDocumentStatus. */
export type WorkflowStatus =
  | "created"
  | "running"
  | "waiting_for_human_review"
  | "completed"
  | "rejected"
  | "failed";

export interface DocumentationSection {
  name: string;
  text: string;
  provenance: string;
  citation_ids: string[];
  patient_source_ids: string[];
}

/** Review DTO for an AI-generated draft. Not a ClinicalDocument. */
export interface DocumentationDraft {
  document_type: string;
  content: string;
  sections: DocumentationSection[];
  missing_information: string[];
  document_insufficient: boolean;
  prompt_version: string | null;
  llm_model: string | null;
}

export interface KnowledgePassage {
  chunk_id: string;
  document_id: string;
  title: string;
  section: string;
  version: string;
  source_reference: string;
  final_rank: number | null;
}

export interface KnowledgeEvidence {
  evidence_found: boolean;
  query: string | null;
  passages: KnowledgePassage[];
}

/** `POST /api/v1/knowledge/retrieve` — the full ranking signals for one search. */
export type KnowledgeStrategy = "hybrid" | "semantic" | "lexical";

export interface RankedKnowledgePassage {
  chunk_id: string;
  document_id: string;
  title: string;
  text: string;
  section: string;
  source_reference: string;
  semantic_score: number | null;
  lexical_score: number | null;
  fusion_score: number;
  rerank_score: number | null;
  final_rank: number;
}

export interface KnowledgeRetrievalMetadata {
  query: string;
  strategy: string;
  top_k: number;
  semantic_candidate_count: number;
  lexical_candidate_count: number;
  fused_candidate_count: number;
  reranked: boolean;
  final_result_count: number;
  evidence_found: boolean;
  embedding_model: string;
  embedding_dimension: number;
  reranker_model: string | null;
  rrf_k: number;
  latency_ms: number;
  min_rerank_score?: number | null;
  below_threshold_count?: number;
}

export interface KnowledgeRetrieveResponse {
  query: string;
  results: RankedKnowledgePassage[];
  retrieval_metadata: KnowledgeRetrievalMetadata;
}

export interface HumanReviewRequest {
  type: string;
  workflow_id: string;
  encounter_id: string;
  clinical_document_id: string | null;
  message: string;
}

export interface Workflow {
  workflow_id: string;
  encounter_id: string;
  status: WorkflowStatus;
  current_stage: string | null;
  updated_at: string | null;
  pending_review: HumanReviewRequest | null;
  clinical_document_id: string | null;
  documentation_draft: DocumentationDraft | null;
  knowledge_evidence: KnowledgeEvidence | null;
  regeneration_attempt: number;
  max_regeneration_attempts: number;
  regeneration_limit_reached: boolean;
  current_revision_id: string | null;
  /** The checkpoint implies records that are missing; POST /reconcile repairs them (BE-17). */
  needs_reconciliation?: boolean;
}

/** One immutable generated draft version. Not a ClinicalDocument. */
export interface DocumentRevision {
  id: string;
  workflow_id: string;
  encounter_id: string;
  clinical_document_id: string | null;
  version_number: number;
  generation_attempt: number;
  content: string;
  document_type: string | null;
  sections: DocumentationSection[];
  missing_information: string[];
  document_insufficient: boolean;
  prompt_version: string | null;
  llm_model: string | null;
  source_revision_id: string | null;
  reviewer_feedback: string | null;
  reviewer_id: string | null;
  created_at: string | null;
}

export type ReviewDecision = "approve" | "reject";

/* --- Phase 11A: appointment & patient intake ---------------------------- */

export type PatientMatchStatus = "matched" | "new" | "ambiguous";

export interface PatientIdentity {
  first_name?: string | null;
  last_name?: string | null;
  date_of_birth?: string | null;
  phone_number?: string | null;
  email?: string | null;
}

export interface PatientMatchCandidate {
  patient_id: string;
  first_name: string;
  last_name: string;
  date_of_birth: string;
  matched_identifiers: string[];
  mismatched_identifiers: string[];
}

export interface PatientMatchResult {
  status: PatientMatchStatus;
  candidates: PatientMatchCandidate[];
  reason: string;
}

export interface Demographics {
  first_name: string;
  last_name: string;
  date_of_birth: string;
  sex: Sex;
  phone_number: string;
  email: string | null;
  address: string | null;
}

export interface SymptomReport {
  name: string;
  description: string;
  onset: string | null;
  duration: string | null;
  severity: string | null;
  patient_stated_associated_symptoms: string[];
  patient_stated_concerns: string[];
}

export interface SymptomIntake {
  chief_concern: string;
  symptoms: SymptomReport[];
}

export type IntakeSessionStatus =
  | "identifying"
  | "needs_demographics"
  | "needs_symptoms"
  | "questioning"
  | "ready_for_review"
  | "completed"
  | "abandoned";

export interface IntakeQuestion {
  question_id: string;
  prompt: string;
  targets_field: string;
  source: "deterministic" | "llm_proposed";
}

export interface IntakeAnswer {
  question_id: string;
  answer_text: string;
}

export type IntakeDeclineReason = "skipped" | "unavailable";

export interface IntakeDecline {
  question_id: string;
  targets_field: string;
  reason: IntakeDeclineReason;
}

export interface IntakeState {
  session_id: string;
  patient_id: string | null;
  encounter_id: string | null;
  flow: "new_patient" | "returning_patient";
  known_information: Record<string, unknown>;
  missing_information: string[];
  questions_asked: IntakeQuestion[];
  answers: IntakeAnswer[];
  current_question: IntakeQuestion | null;
  skipped_questions: IntakeDecline[];
  completion_status:
    | "in_progress"
    | "awaiting_answer"
    | "ready_for_review"
    | "completed"
    | "abandoned";
  /** Where each answered field's value came from (AUD-022). */
  field_provenance?: Record<string, IntakeAnswerProvenance>;
  /** Fields the patient mentioned while answering another question; never answers. */
  unconfirmed_mentions?: Record<string, string>;
}

/**
 * `model_extracted`: the AI read the value out of the answer.
 * `verbatim_answer`: the patient's own words, recorded as typed.
 */
export type IntakeAnswerProvenance = "model_extracted" | "verbatim_answer";

export interface DemographicsReview {
  known: Record<string, unknown>;
  missing: string[];
  newly_supplied: string[];
  updated: Record<string, [unknown, unknown]>;
}

export interface IntakeStateView {
  status: IntakeSessionStatus;
  state: IntakeState;
  demographics_review: DemographicsReview | null;
  history: PatientHistory | null;
  match: PatientMatchResult | null;
  /** Identify-step details offered back to later steps (AUD-048). */
  prefill?: IntakePrefill | null;
}

/** What was typed when identifying the patient; pre-fills, never records. */
export interface IntakePrefill {
  first_name: string | null;
  last_name: string | null;
  date_of_birth: string | null;
  phone_number: string | null;
  email: string | null;
  reason_for_visit: string | null;
}

export type HistoricalFactStatus = "current" | "superseded" | "unknown";

export type HistoricalFactSourceKind = "patient_reported" | "clinician_documented";

/**
 * One dated, provenance-bearing historical fact. `recorded_at` is null when
 * the source does not record a date - it is never invented, and such a fact is
 * reported as `unknown` rather than assumed current.
 */
export interface HistoricalFact {
  value: string;
  field: string;
  recorded_at: string | null;
  encounter_id: string;
  intake_id: string | null;
  document_id: string | null;
  source_kind: HistoricalFactSourceKind;
  status: HistoricalFactStatus;
}

export interface HistoryDocument {
  document_id: string;
  content: string;
}

export interface PatientHistoryItem {
  encounter_id: string;
  reason: string;
  created_at: string;
  intake_id: string | null;
  intake_fields: Record<string, unknown>;
  documents: HistoryDocument[];
  documents_truncated: boolean;
}

/**
 * Demographics safe to surface in a retrieval result. Mirrors the Phase 4
 * policy that contact details stay in the database.
 */
export interface PatientDemographicsSummary {
  first_name: string;
  last_name: string;
  date_of_birth: string;
  sex: Sex;
}

export interface PatientHistory {
  patient_id: string;
  demographics: PatientDemographicsSummary;
  prior_encounters: PatientHistoryItem[];
  medications: HistoricalFact[];
  allergies: HistoricalFact[];
  investigations: HistoricalFact[];
  documented_diagnoses: HistoricalFact[];
  has_history: boolean;
  encounter_limit: number;
  document_limit_per_encounter: number;
  encounters_truncated: boolean;
  created_from: string | null;
  created_to: string | null;
  retrieved_at: string;
}

/* --- Phase 11B: pre-visit clinical context & summary --------------------- */

export type InformationGapStatus = "not_asked" | "declined" | "unavailable" | "unknown";

export type InformationGapOrigin = "intake" | "record";

export interface InformationGap {
  field: string;
  status: InformationGapStatus;
  origin: InformationGapOrigin;
  detail: string;
}

export interface ClaimSource {
  source_kind: HistoricalFactSourceKind;
  encounter_id: string | null;
  intake_id: string | null;
  document_id: string | null;
  recorded_at: string | null;
}

export type ClaimedFactField =
  | "allergies"
  | "medications"
  | "vitals"
  | "labs"
  | "procedures"
  | "history"
  | "other";

export type FactVerdict = "supported" | "contradicted" | "unverifiable" | "unsupported";

/**
 * The grounding cascade step that produced the verdict. Values are stable
 * codes from the shared production grounding module.
 */
export type VerdictReason =
  | "override"
  | "S3"
  | "U1"
  | "S1"
  | "S2"
  | "U2"
  | "U3"
  | "U4"
  | "U5"
  | "U6"
  | "value_conflict"
  | "polarity"
  | "supported";

export interface SummaryClaim {
  field: ClaimedFactField;
  value: string;
  source_id: string | null;
  verdict: FactVerdict;
  verdict_reason: VerdictReason;
  /** Internal evidence reference strings. Traceability only. */
  evidence_refs: string[];
  /** The same evidence in clinical identifiers - this is what the UI shows. */
  provenance: ClaimSource[];
  status: HistoricalFactStatus;
}

export interface SummaryConflict {
  field: string;
  values: string[];
  newer_value: string | null;
  older_value: string | null;
  source_dates: (string | null)[];
  provenance: ClaimSource[];
  reason: VerdictReason;
}

export interface HistoryBounds {
  encounter_limit: number;
  document_limit_per_encounter: number;
  encounters_truncated: boolean;
  created_from: string | null;
  created_to: string | null;
  retrieved_at: string;
}

export type GenerationStatus = "generated" | "degraded" | "failed";

export type FieldProvenance =
  | "patient_record"
  | "knowledge_evidence"
  | "synthesis"
  | "unavailable"
  | "unknown"
  | "insufficient_evidence"
  | "clinician_required";

export interface PreVisitSummarySection {
  name: string;
  text: string;
  provenance: FieldProvenance;
  citation_ids: string[];
  patient_source_ids: string[];
}

export interface PreVisitSummaryPayload {
  generation_status: GenerationStatus;
  /** `null` is a legitimate degraded state, not an empty summary. */
  narrative: string | null;
  sections: PreVisitSummarySection[];
  claims: SummaryClaim[];
  dropped_claims: SummaryClaim[];
  conflicts: SummaryConflict[];
  gaps: InformationGap[];
  facts: HistoricalFact[];
  has_history: boolean;
  history_bounds: HistoryBounds;
  /** Generated sentences withheld because the record does not support them (absent on old rows). */
  withheld_narrative_sentences?: number;
}

export interface PreVisitSummary {
  id: string;
  patient_id: string;
  encounter_id: string | null;
  /** Generation-order metadata on an immutable row - not a mutable version. */
  version: number;
  payload: PreVisitSummaryPayload;
  prompt_version: string | null;
  assertion_lexicon_version: string | null;
  correlation_id: string | null;
  created_by_id: string;
  created_at: string;
}

export interface PreVisitSummaryRequest {
  patient_id: string;
  encounter_id?: string | null;
  intake_session_id?: string | null;
  encounter_limit?: number;
  created_from?: string | null;
  created_to?: string | null;
}

/* --- Phase 11C: clinical workflow proposals ------------------------------- */

export type ProposalKind =
  | "review_medication_list"
  | "confirm_missing_information"
  | "reconcile_conflicting_records"
  | "confirm_during_visit"
  | "other_workflow_review";

export type ProposalStatus = "proposed" | "accepted" | "modified" | "rejected";

export interface ProposalProvenance {
  llm_provider: string | null;
  llm_model: string | null;
  prompt_version: string | null;
  proposal_schema_version: string | null;
  assertion_lexicon_version: string | null;
}

export interface ClinicalProposal {
  id: string;
  patient_id: string;
  encounter_id: string | null;
  /** Generation-order / concurrency token. Decisions carry `expected_version`. */
  version: number;
  kind: ProposalKind;
  action: string;
  rationale: string;
  grounding_verdict: FactVerdict;
  grounding_reason: VerdictReason;
  evidence: ClaimSource[];
  /** Internal reference strings. Traceability only - never shown as identifiers. */
  evidence_refs: string[];
  conflicts: SummaryConflict[];
  gaps: InformationGap[];
  status: ProposalStatus;
  proposer: ProposalProvenance;
  correlation_id: string | null;
  created_by_id: string;
  created_at: string;
  updated_at: string | null;
}

export interface ProposalDecision {
  id: string;
  proposal_id: string;
  proposal_version: number;
  decision: ProposalStatus;
  decided_by: string;
  decided_at: string;
  decision_reason: string | null;
  modification: string | null;
  /** The proposal exactly as displayed when the decision was made. */
  proposal_snapshot: ClinicalProposal;
  correlation_id: string | null;
}

export interface ProposalDecisionRequest {
  decision: Exclude<ProposalStatus, "proposed">;
  expected_version: number;
  decision_reason?: string | null;
  modification?: string | null;
}

export interface ProposalDecisionResponse {
  proposal: ClinicalProposal;
  decision: ProposalDecision;
}

export interface ClinicalProposalGenerateRequest {
  patient_id: string;
  encounter_id?: string | null;
  encounter_limit?: number;
}

export interface ProposalGenerationResult {
  items: ClinicalProposal[];
  total: number;
}

/* --- Phase 12: patient record extensions --------------------------------- */

/**
 * One asserted medication in a patient's medication history. A record of what
 * has been stated, not a prescription: nothing here is an order, and every
 * field except the name may be null because a real history entry is
 * frequently partial.
 */
export type MedicationStatus = "active" | "on_hold" | "stopped" | "completed";

export interface MedicationRecord {
  id: string;
  /** Optimistic-concurrency version; edits must send it back (AUD-050). */
  version: number;
  patient_id: string;
  encounter_id: string | null;
  name: string;
  strength: string | null;
  dose: string | null;
  route: string | null;
  frequency: string | null;
  indication: string | null;
  status: MedicationStatus;
  start_date: string | null;
  end_date: string | null;
  prescribed_by_id: string | null;
  notes: string | null;
  created_by_id: string;
  created_at: string;
  updated_at: string;
}

export type PatientFileCategory =
  | "medication"
  | "lab_result"
  | "imaging"
  | "referral"
  | "consent"
  | "other";

/**
 * Metadata for one attachment. The bytes are only ever fetched through
 * `/api/v1/patient-files/{id}/content`; the backend's internal storage name is
 * deliberately not part of this shape.
 */
export interface PatientFile {
  id: string;
  patient_id: string;
  encounter_id: string | null;
  category: PatientFileCategory;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  description: string | null;
  uploaded_by_id: string;
  created_at: string;
  updated_at: string;
}

export type InvoiceStatus = "draft" | "issued" | "partially_paid" | "paid" | "void";

export type PaymentMethod = "cash" | "card" | "bank_transfer" | "insurance" | "other";

/**
 * Every monetary field is an integer in **minor units** (cents for USD). The
 * `*_minor` suffix is part of the name so the scale is never ambiguous at a
 * call site. No request body ever carries a total: subtotal, total and
 * balance_due are computed by the backend from the lines and payments.
 */
export interface Invoice {
  id: string;
  patient_id: string;
  encounter_id: string | null;
  invoice_number: string;
  status: InvoiceStatus;
  issue_date: string | null;
  due_date: string | null;
  currency: string;
  subtotal_minor: number;
  tax_minor: number;
  total_minor: number;
  amount_paid_minor: number;
  balance_due_minor: number;
  notes: string | null;
  created_by_id: string;
  created_at: string;
  updated_at: string;
}

export interface InvoiceLine {
  id: string;
  invoice_id: string;
  description: string;
  quantity: number;
  unit_price_minor: number;
  line_total_minor: number;
  created_at: string;
}

export interface Payment {
  id: string;
  invoice_id: string;
  amount_minor: number;
  method: PaymentMethod;
  reference: string | null;
  paid_at: string;
  recorded_by_id: string;
  created_at: string;
}

export interface InvoiceLineInput {
  description: string;
  quantity: number;
  unit_price_minor: number;
}

export type CounsellingCategory =
  | "medication"
  | "lifestyle"
  | "diet"
  | "disease_education"
  | "procedure_consent"
  | "discharge"
  | "other";

export type CounsellingFormat = "in_person" | "phone" | "video" | "written";

export type CounsellingOutcome = "understood" | "partially_understood" | "needs_follow_up";

export interface CounsellingSession {
  id: string;
  /** Optimistic-concurrency version; edits must send it back (AUD-050). */
  version: number;
  patient_id: string;
  encounter_id: string | null;
  topic: string;
  category: CounsellingCategory;
  format: CounsellingFormat;
  session_date: string;
  duration_minutes: number | null;
  counsellor_id: string;
  summary: string;
  understanding: CounsellingOutcome;
  materials_provided: string | null;
  follow_up_required: boolean;
  follow_up_notes: string | null;
  recorded_by_id: string;
  created_at: string;
  updated_at: string;
}
