import { cx } from "@/lib/cx";

/**
 * The single status vocabulary for the whole application.
 *
 * Every status string the backend can emit — across encounters, clinical
 * documents, intake, appointments, workflows, audit outcomes, and the
 * patient-record extensions — maps to exactly one tone and one human label
 * here. Pages and features never invent their own status colors or spellings;
 * an unknown string renders neutral with its raw (de-snaked) value so a
 * contract drift is visible rather than silently mis-colored.
 *
 * Tone semantics (fixed):
 * - `neutral`  — inactive / not yet started / default
 * - `info`     — in progress, scheduled work moving through the system
 * - `success`  — done and good (finalized, completed, paid…)
 * - `warning`  — waiting on a human (review queues) or partially complete
 * - `danger`   — rejected / failed; needs attention
 * - `muted`    — terminal-but-inactive (cancelled, abandoned, void)
 */
export type StatusTone =
  | "neutral"
  | "info"
  | "success"
  | "warning"
  | "danger"
  | "muted";

interface StatusSpec {
  tone: StatusTone;
  /** Overrides the default `status.replace(/_/g, " ")` label. */
  label?: string;
}

const STATUS_MAP: Record<string, StatusSpec> = {
  // Encounters & appointments
  scheduled: { tone: "neutral" },
  in_progress: { tone: "info", label: "In progress" },
  completed: { tone: "success" },
  cancelled: { tone: "muted" },

  // Clinical documents
  drafted: { tone: "neutral" },
  pending_review: { tone: "warning", label: "Pending review" },
  finalized: { tone: "success" },
  rejected: { tone: "danger" },

  // Manual intake validation
  complete: { tone: "success" },
  incomplete: { tone: "warning" },

  // Patient intake sessions
  identifying: { tone: "neutral" },
  needs_demographics: { tone: "info", label: "Needs demographics" },
  needs_symptoms: { tone: "info", label: "Needs symptoms" },
  questioning: { tone: "info" },
  ready_for_review: { tone: "warning", label: "Ready for review" },
  abandoned: { tone: "muted" },

  // Orchestration workflows
  created: { tone: "neutral" },
  running: { tone: "info" },
  waiting_for_human_review: { tone: "warning", label: "Awaiting review" },
  failed: { tone: "danger" },

  // Audit outcomes
  success: { tone: "success" },
  failure: { tone: "danger" },

  // Medication records (patient-record extension)
  active: { tone: "success" },
  on_hold: { tone: "warning", label: "On hold" },
  stopped: { tone: "muted" },

  // Invoicing
  draft: { tone: "neutral" },
  issued: { tone: "info" },
  partially_paid: { tone: "warning", label: "Partially paid" },
  paid: { tone: "success" },
  void: { tone: "muted" },

  // Counselling outcomes
  understood: { tone: "success" },
  partially_understood: { tone: "warning", label: "Partially understood" },
  needs_follow_up: { tone: "danger", label: "Needs follow-up" },
};

function specFor(status: string): StatusSpec {
  return STATUS_MAP[status] ?? { tone: "neutral" };
}

export function StatusBadge({
  status,
  className,
}: {
  status: string;
  className?: string;
}) {
  const spec = specFor(status);
  const raw = spec.label ?? status.replace(/_/g, " ");
  const label = raw.charAt(0).toUpperCase() + raw.slice(1);
  return (
    <span className={cx("status", `status-${spec.tone}`, className)}>
      {label}
    </span>
  );
}
