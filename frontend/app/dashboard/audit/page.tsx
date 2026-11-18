import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { AuditEvent, Page as ApiPage } from "@/lib/types";

const PAGE_SIZE = 30;

export default async function AuditTrailPage({
  searchParams,
}: {
  searchParams: Promise<{ entity_type?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard");

  const { entity_type: entityType, offset: offsetParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;

  const result = await apiGet<ApiPage<AuditEvent>>("/api/v1/audit-events", {
    entity_type: entityType,
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <div className="page-header">
        <div>
          <h1>Audit trail</h1>
          <p className="muted">{result.data?.total ?? 0} events</p>
        </div>
      </div>

      <form className="filter-bar" method="GET">
        <select name="entity_type" defaultValue={entityType ?? ""}>
          <option value="">All entity types</option>
          <option value="patient">Patient</option>
          <option value="encounter">Encounter</option>
          <option value="intake_record">Intake record</option>
          <option value="clinical_document">Clinical document</option>
          <option value="appointment">Appointment</option>
        </select>
        <button type="submit" className="secondary">
          Filter
        </button>
      </form>

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No audit events found.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>When</th>
              <th>Actor</th>
              <th>Action</th>
              <th>Entity</th>
              <th>Outcome</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((event) => (
              <tr key={event.id}>
                <td>{new Date(event.created_at).toLocaleString()}</td>
                <td>{event.actor_id ?? "system"}</td>
                <td>{event.action.replace(/_/g, " ")}</td>
                <td>
                  {event.entity_type} / {event.entity_id.slice(0, 8)}…
                </td>
                <td>
                  <StatusBadge status={event.outcome} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {result.data && (
        <PaginationControls
          total={result.data.total}
          limit={result.data.limit}
          offset={result.data.offset}
          basePath="/dashboard/audit"
          extraParams={{ entity_type: entityType }}
        />
      )}
    </main>
  );
}
