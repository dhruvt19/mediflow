import { Download, ScrollText } from "lucide-react";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PaginationControls } from "@/components/PaginationControls";
import { buttonClasses } from "@/components/ui/Button";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { AUDIT_EXPORT_ROW_CAP, auditExportHref } from "@/lib/audit-export";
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
    <div className="page-content">
      <PageHeader
        icon={ScrollText}
        title="Audit trail"
        description={
          <>
            {result.data?.total ?? 0} events
            {(result.data?.total ?? 0) > AUDIT_EXPORT_ROW_CAP &&
              ` · export includes the ${AUDIT_EXPORT_ROW_CAP.toLocaleString("en-US")} most recent`}
          </>
        }
        actions={
          // A plain link: the BFF route streams the backend's file, which names itself.
          <a
            href={auditExportHref({ entity_type: entityType })}
            className={buttonClasses({ variant: "secondary" })}
            download
          >
            <Download size={15} aria-hidden="true" />
            Export CSV
          </a>
        }
      />

      <form className="filter-bar" method="GET">
        <select name="entity_type" defaultValue={entityType ?? ""}>
          <option value="">All entity types</option>
          <option value="patient">Patient</option>
          <option value="encounter">Encounter</option>
          <option value="intake_record">Intake record</option>
          <option value="clinical_document">Clinical document</option>
          <option value="appointment">Appointment</option>
          <option value="medication_record">Medication record</option>
          <option value="counselling_session">Counselling session</option>
          <option value="patient_file">Patient file</option>
          <option value="api_route">Route (access denied)</option>
          <option value="audit_log">Audit log export</option>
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
    </div>
  );
}
