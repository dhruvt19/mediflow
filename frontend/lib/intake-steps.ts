import type { IntakeSessionStatus } from "@/lib/types";

/**
 * Which step of the interview the user is on, derived from the backend's
 * session status.
 *
 * This is an explicit, exhaustive mapping rather than an index lookup: the
 * backend statuses (`needs_demographics`, …) and the human-facing step labels
 * ("Demographics", …) are different vocabularies, and comparing them directly
 * silently produced step 0 forever. `Record<IntakeSessionStatus, …>` makes
 * TypeScript reject the build if a new status is ever added without a step.
 */

export const INTAKE_STEP_LABELS = [
  "Identify",
  "Demographics",
  "Symptoms",
  "Questions",
  "Review",
] as const;

export type IntakeStep = (typeof INTAKE_STEP_LABELS)[number];

export const INTAKE_STEP_BY_STATUS: Record<IntakeSessionStatus, IntakeStep> = {
  identifying: "Identify",
  needs_demographics: "Demographics",
  needs_symptoms: "Symptoms",
  questioning: "Questions",
  ready_for_review: "Review",
  completed: "Review",
  abandoned: "Identify",
};

/** 1-based step number for the progress list, or 0 when the intake is closed. */
export function intakeStepNumber(status: IntakeSessionStatus): number {
  if (status === "abandoned") return 0;
  return INTAKE_STEP_LABELS.indexOf(INTAKE_STEP_BY_STATUS[status]) + 1;
}

export function isTerminalStatus(status: IntakeSessionStatus): boolean {
  return status === "completed" || status === "abandoned";
}
