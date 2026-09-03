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
};

export function StatusBadge({ status }: { status: string }) {
  const className = STATUS_CLASSES[status] ?? "status-badge status-neutral";
  return <span className={className}>{status.replace(/_/g, " ")}</span>;
}
