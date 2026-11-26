import { Plus, Stethoscope } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { StatusTabs } from "@/components/tables/StatusTabs";
import { EncountersTable, type EncounterRow } from "@/components/tables/EncountersTable";
import { buttonClasses } from "@/components/ui/Button";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { parseListParams } from "@/lib/list-params";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type { Encounter, EncounterStatus, Page as ApiPage } from "@/lib/types";

const STATUS_TABS: { value: EncounterStatus | ""; label: string }[] = [
  { value: "", label: "All" },
  { value: "scheduled", label: "Scheduled" },
  { value: "in_progress", label: "In progress" },
  { value: "completed", label: "Completed" },
  { value: "cancelled", label: "Cancelled" },
];

export default async function EncountersPage({
  searchParams,
}: {
  searchParams: Promise<{ status_filter?: string; limit?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const raw = await searchParams;
  const { limit, offset } = parseListParams(raw);
  const activeStatus = STATUS_TABS.some((tab) => tab.value === raw.status_filter)
    ? (raw.status_filter as EncounterStatus | "")
    : "";

  const result = await apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
    status_filter: activeStatus || undefined,
    limit,
    offset,
  });

  const encounters = result.data?.items ?? [];
  const patientNames = await resolvePatientNames(
    encounters.map((encounter) => encounter.patient_id),
  );
  const rows: EncounterRow[] = encounters.map((encounter) => ({
    id: encounter.id,
    patientId: encounter.patient_id,
    patientName: patientNames.get(encounter.patient_id) ?? null,
    reason: encounter.reason,
    status: encounter.status,
    createdAt: encounter.created_at,
    createdLabel: formatDateTime(encounter.created_at),
  }));

  const isDoctor = user.role === "doctor";

  return (
    <div className="page-content page-fill">
      <PageHeader
        icon={Stethoscope}
        title="Encounters"
        description={
          result.data
            ? `${isDoctor ? "Your assigned encounters" : "All encounters"} · ${result.data.total} total`
            : isDoctor
              ? "Your assigned encounters"
              : "All encounters"
        }
        actions={
          user.role === "admin" ? (
            <Link href="/dashboard/encounters/new" className={buttonClasses({})}>
              <Plus size={15} aria-hidden="true" />
              New encounter
            </Link>
          ) : undefined
        }
      />

      <StatusTabs
        basePath="/dashboard/encounters"
        tabs={STATUS_TABS}
        active={activeStatus}
        limit={limit}
      />

      <ErrorBanner message={result.error?.message ?? null} />

      <EncountersTable
        rows={rows}
        total={result.data?.total ?? 0}
        limit={limit}
        offset={offset}
        emptyTitle={
          activeStatus ? `No ${activeStatus.replace(/_/g, " ")} encounters` : "No encounters found"
        }
        emptyBody={
          isDoctor
            ? "Encounters appear here once an administrator assigns them to you."
            : "Create an encounter to start a clinical workflow."
        }
      />
    </div>
  );
}
