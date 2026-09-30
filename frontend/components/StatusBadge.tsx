/**
 * Renders a lifecycle status as a colored badge. Purely presentational —
 * the backend is the sole authority on what status a resource is
 * actually in; this component only maps that string to a CSS class.
 */

const STATUS_CLASSES: Record<string, string> = {
  scheduled: "status-badge status-neutral",
  in_progress: "status-badge status-info",
  completed: "status-badge status-success",
  cancelled: "status-badge status-muted",
  drafted: "status-badge status-neutral",
  pending_review: "status-badge status-warning",
  finalized: "status-badge status-success",
  rejected: "status-badge status-error",
  complete: "status-badge status-success",
  incomplete: "status-badge status-warning",
  success: "status-badge status-success",
  failure: "status-badge status-error",
  // Phase 12: medication history
  active: "status-badge status-success",
  on_hold: "status-badge status-warning",
  stopped: "status-badge status-muted",
  // Phase 12: invoicing
  draft: "status-badge status-neutral",
  issued: "status-badge status-info",
  partially_paid: "status-badge status-warning",
  paid: "status-badge status-success",
  void: "status-badge status-muted",
  // Phase 12: counselling outcome
  understood: "status-badge status-success",
  partially_understood: "status-badge status-warning",
  needs_follow_up: "status-badge status-error",
};

export function StatusBadge({ status }: { status: string }) {
  const className = STATUS_CLASSES[status] ?? "status-badge status-neutral";
  return <span className={className}>{status.replace(/_/g, " ")}</span>;
}
