import { Download, ScrollText } from "lucide-react";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { AuditTable, type AuditRow } from "@/components/tables/AuditTable";
import { QueryFilterSelect } from "@/components/tables/QueryFilterSelect";
import { buttonClasses } from "@/components/ui/Button";
import { apiGet } from "@/lib/api";
import { AUDIT_EXPORT_ROW_CAP, auditExportHref } from "@/lib/audit-export";
import { formatDateTime } from "@/lib/format";
import { parseListParams } from "@/lib/list-params";
import { getCurrentUser } from "@/lib/session";
import { resolveUserNames } from "@/lib/user-names";
import type { AuditEvent, Page as ApiPage } from "@/lib/types";

const ENTITY_TYPES = [
  { value: "", label: "All entity types" },
  { value: "patient", label: "Patient" },
  { value: "encounter", label: "Encounter" },
  { value: "intake_record", label: "Intake record" },
  { value: "clinical_document", label: "Clinical document" },
  { value: "appointment", label: "Appointment" },
  { value: "medication_record", label: "Medication record" },
  { value: "counselling_session", label: "Counselling session" },
  { value: "patient_file", label: "Patient file" },
  { value: "api_route", label: "Route (access denied)" },
  { value: "audit_log", label: "Audit log export" },
];

export default async function AuditTrailPage({
  searchParams,
}: {
  searchParams: Promise<{ entity_type?: string; limit?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard");

  const raw = await searchParams;
  const entityType = ENTITY_TYPES.some((type) => type.value === raw.entity_type)
    ? (raw.entity_type ?? "")
    : "";
  const { limit, offset } = parseListParams(raw);

  const result = await apiGet<ApiPage<AuditEvent>>("/api/v1/audit-events", {
    entity_type: entityType || undefined,
    limit,
    offset,
  });

  const events = result.data?.items ?? [];
  const actorNames = await resolveUserNames(
    user,
    events.map((event) => event.actor_id)
  );

  const rows: AuditRow[] = events.map((event) => ({
    id: event.id,
    createdAt: event.created_at,
    createdLabel: formatDateTime(event.created_at),
    actorId: event.actor_id,
    actorName: event.actor_id ? (actorNames.get(event.actor_id) ?? null) : null,
    action: event.action,
    entityType: event.entity_type,
    entityId: event.entity_id,
    outcome: event.outcome,
  }));
  const total = result.data?.total ?? 0;

  return (
    <div className="page-content page-fill">
      <PageHeader
        icon={ScrollText}
        title="Audit trail"
        description={
          <>
            {total} events
            {total > AUDIT_EXPORT_ROW_CAP &&
              ` · export includes the ${AUDIT_EXPORT_ROW_CAP.toLocaleString("en-US")} most recent`}
          </>
        }
        actions={
          // A plain link: the BFF route streams the backend's file, which names itself.
          <a
            href={auditExportHref({ entity_type: entityType || undefined })}
            className={buttonClasses({ variant: "secondary" })}
            download
          >
            <Download size={15} aria-hidden="true" />
            Export CSV
          </a>
        }
      />

      <ErrorBanner message={result.error?.message ?? null} />

      <AuditTable
        rows={rows}
        total={total}
        limit={limit}
        offset={offset}
        toolbar={
          <QueryFilterSelect
            param="entity_type"
            value={entityType}
            options={ENTITY_TYPES}
            label="Filter by entity type"
          />
        }
      />
    </div>
  );
}
