/**
 * Shown inside the dashboard shell while a page fetches its data on the
 * server (AUD-043). Without it a click on a slow page (an AI-backed view, a
 * long list) gave no feedback at all, inviting a second click.
 *
 * The placeholder bars use the existing `.skeleton` style; the visible text
 * and `role="status"` tell screen-reader users the same thing.
 */
export default function DashboardLoading() {
  return (
    <div className="page-content" role="status" aria-live="polite" aria-busy="true">
      <p className="muted">Loading…</p>
      <span className="skeleton" aria-hidden="true" style={{ height: 28, width: "40%" }} />
      <span className="skeleton" aria-hidden="true" style={{ height: 16, width: "70%", marginTop: 12 }} />
      <span className="skeleton" aria-hidden="true" style={{ height: 160, width: "100%", marginTop: 20 }} />
    </div>
  );
}
