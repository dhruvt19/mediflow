/**
 * Pure presentation rules for the Pre-Visit Copilot.
 *
 * Kept free of React and free of I/O so the epistemic labelling the feature
 * depends on is a single, auditable mapping rather than logic scattered
 * through components. Nothing here interprets clinical meaning or derives a
 * fact: it only decides how the backend's own values are described.
 */

import type {
  ClaimSource,
  FactVerdict,
  GenerationStatus,
  HistoryBounds,
  InformationGapStatus,
  VerdictReason,
} from "@/lib/types";

export const GENERATION_STATUS_LABEL: Record<GenerationStatus, string> = {
  generated: "Complete",
  degraded: "AI narrative unavailable",
  failed: "Generation failed",
};

export const GAP_STATUS_LABEL: Record<InformationGapStatus, string> = {
  not_asked: "Not asked",
  declined: "Declined",
  unavailable: "Unavailable",
  unknown: "Unknown",
};

/**
 * Epistemic category of a claim. Displayed as text as well as styling, so the
 * distinction is never conveyed by colour alone.
 */
export const VERDICT_LABEL: Record<string, string> = {
  supported: "Supported by the record",
  contradicted: "Contradicted by the record",
  unverifiable: "Not verifiable from the record",
  unsupported: "Not supported by the record",
};

/** Human-readable description of the grounding cascade step. */
export const VERDICT_REASON_LABEL: Record<VerdictReason, string> = {
  override: "declared contradiction",
  S3: "the claim asserts no value",
  U1: "no evidence in the record",
  S1: "unverifiable source",
  S2: "concept absent from the record",
  U2: "only a related concept is present",
  U3: "the evidence conflicts with itself",
  U4: "outside the parseable evidence",
  U5: "the evidence is uncertain",
  U6: "the value is not established",
  value_conflict: "the record holds a different value",
  polarity: "the record denies this",
  supported: "established",
};

export function isSupported(claim: { verdict: FactVerdict }): boolean {
  return claim.verdict === "supported";
}

/**
 * A claim is only presented as established when the grounding cascade said so.
 * Everything else is shown as dropped-with-reason, never as fact.
 */
export function claimEpistemicLabel(claim: {
  verdict: FactVerdict;
  verdict_reason: VerdictReason;
}): string {
  return VERDICT_LABEL[claim.verdict] ?? "Status unknown";
}

/** True when the evidence the summary was built from was deliberately bounded. */
export function hasTruncatedEvidence(bounds: HistoryBounds): boolean {
  return bounds.encounters_truncated;
}

/**
 * Where one claim came from, in clinical terms. Internal reference strings are
 * never shown as if they were clinical identifiers.
 */
export function describeClaimSource(source: ClaimSource): string {
  const parts: string[] = [];
  if (source.source_kind === "clinician_documented") {
    parts.push("Clinician-documented");
  } else if (source.source_kind === "patient_reported") {
    parts.push("Patient-reported");
  }
  if (source.document_id) parts.push(`document ${shortId(source.document_id)}`);
  if (source.intake_id) parts.push(`intake record ${shortId(source.intake_id)}`);
  if (source.encounter_id) parts.push(`encounter ${shortId(source.encounter_id)}`);
  parts.push(source.recorded_at ? `recorded ${formatDate(source.recorded_at)}` : "date unknown");
  return parts.join(" · ");
}

export function describeBounds(bounds: HistoryBounds): string {
  const from = bounds.created_from ? formatDate(bounds.created_from) : "the beginning";
  const to = bounds.created_to ? formatDate(bounds.created_to) : "now";
  return `History reviewed: ${from} – ${to} (up to ${bounds.encounter_limit} encounters)`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Shorten an opaque identifier for display. Real identifiers stay readable
 * enough to correlate with the record, without dumping raw UUIDs at the user.
 */
function shortId(value: string): string {
  return value.length > 12 ? `${value.slice(0, 8)}…` : value;
}

/** The five display sections of the copilot, in review order. */
export const COPILOT_SECTIONS = [
  "AI pre-visit summary",
  "Recent history",
  "Medications & prescriptions",
  "Investigations",
  "Information gaps",
  "Conflicting information",
  "Evidence & provenance",
] as const;
