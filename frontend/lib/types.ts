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
