/**
 * Pure presentation rules for the clinical-proposal review UI.
 *
 * Free of React and I/O so the epistemic labelling is a single auditable
 * mapping. Nothing here decides anything: the backend owns status,
 * authorization, grounding and transitions. This module only decides how the
 * backend's values are *described* to a clinician.
 *
 * Verdict/provenance wording is shared with the Pre-Visit Copilot
 * (`lib/pre-visit.ts`) so the same concept is never described two ways.
 */

import type { ProposalKind, ProposalStatus } from "@/lib/types";

export const PROPOSAL_STATUS_LABEL: Record<ProposalStatus, string> = {
  proposed: "Proposed",
  accepted: "Accepted",
  modified: "Modified",
  rejected: "Rejected",
};

export const PROPOSAL_KIND_LABEL: Record<ProposalKind, string> = {
  review_medication_list: "Medication list review",
  confirm_missing_information: "Missing information",
  reconcile_conflicting_records: "Conflicting records",
  confirm_during_visit: "Confirm during visit",
  other_workflow_review: "Workflow review",
};

export const DECISION_LABEL: Record<Exclude<ProposalStatus, "proposed">, string> = {
  accepted: "Accept",
  modified: "Modify",
  rejected: "Reject",
};

/**
 * Terminal states accept nothing. The backend enforces this; the UI only uses
 * it to avoid offering an action the backend would refuse.
 */
export function isTerminalStatus(status: ProposalStatus): boolean {
  return status !== "proposed";
}

export function isDecided(status: ProposalStatus): boolean {
  return isTerminalStatus(status);
}

/** Client-side mirror of the backend's `is_advisory_language` boundary. */
const PROHIBITED_MODIFICATION = [
  "diagnos",
  "prescri",
  "start ",
  "stop ",
  "increase ",
  "decrease ",
  "dosage",
  "update patient",
  "change medication",
  "delete allergy",
  "modify encounter",
  "change diagnosis",
  "change appointment",
  "write clinical document",
  "execute tool",
  "delete from",
  "update ",
];

/**
 * Convenience guard only - the backend performs the authoritative safety
 * validation. Returning false here simply means the UI will not submit.
 */
export function isSafeModificationText(modification: string): boolean {
  const folded = modification.toLowerCase();
  return !PROHIBITED_MODIFICATION.some((fragment) => folded.includes(fragment));
}

export function trimOrNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

/** Stable, deterministic display order: the backend's order, never ranked. */
export function sortByCreatedAt<T extends { created_at: string }>(items: T[]): T[] {
  return [...items].sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
}
