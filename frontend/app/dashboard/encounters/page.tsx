import { Stethoscope } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PaginationControls } from "@/components/PaginationControls";
import { buttonClasses } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type { Encounter, EncounterStatus, Page as ApiPage } from "@/lib/types";

const PAGE_SIZE = 20;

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
  searchParams: Promise<{ status_filter?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { status_filter: statusFilter, offset: offsetParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;
  const activeStatus = STATUS_TABS.some((tab) => tab.value === statusFilter)
    ? (statusFilter as EncounterStatus | "")
    : "";

  const result = await apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
    status_filter: activeStatus || undefined,
    limit: PAGE_SIZE,
    offset,
  });

  const encounters = result.data?.items ?? [];
  const patientNames = await resolvePatientNames(
    encounters.map((encounter) => encounter.patient_id)
  );

  return (
    <div className="page-content">
      <PageHeader
        icon={Stethoscope}
        title="Encounters"
        description={
          result.data
            ? `${user.role === "doctor" ? "Your assigned encounters" : "All encounters"} · ${result.data.total} total`
            : user.role === "doctor"
              ? "Your assigned encounters"
              : "All encounters"
        }
        actions={
          user.role === "admin" ? (
            <Link href="/dashboard/encounters/new" className={buttonClasses({})}>
              New encounter
            </Link>
          ) : undefined
        }
      />

      <div className="flow">
        <nav className="tabs" aria-label="Filter by status">
          {STATUS_TABS.map((tab) => (
            <Link
              key={tab.value}
              href={tab.value ? `/dashboard/encounters?status_filter=${tab.value}` : "/dashboard/encounters"}
              aria-current={activeStatus === tab.value ? "page" : undefined}
            >
              {tab.label}
            </Link>
          ))}
        </nav>

        <div>
          <ErrorBanner message={result.error?.message ?? null} />

        {result.data && encounters.length === 0 && (
          <EmptyState
            title={
              activeStatus
                ? `No ${activeStatus.replace(/_/g, " ")} encounters`
                : "No encounters found"
            }
            body={
              user.role === "doctor"
                ? "Encounters appear here once an administrator assigns them to you."
                : "Create an encounter to start a clinical workflow."
            }
            action={
              user.role === "admin" ? (
                <Link
                  href="/dashboard/encounters/new"
                  className={buttonClasses({ variant: "secondary" })}
                >
                  New encounter
                </Link>
              ) : undefined
            }
          />
        )}

        {encounters.length > 0 && (
          <DataTable
            label="Encounters"
            columns={[
              { key: "patient", header: "Patient" },
              { key: "reason", header: "Reason" },
              { key: "status", header: "Status" },
              { key: "created", header: "Created" },
            ]}
            rows={encounters}
            rowKey={(encounter) => encounter.id}
            renderRow={(encounter) => [
              patientNames.get(encounter.patient_id) ?? "—",
              <Link key="r" href={`/dashboard/encounters/${encounter.id}`}>
                {encounter.reason}
              </Link>,
              <StatusBadge key="s" status={encounter.status} />,
              formatDateTime(encounter.created_at),
            ]}
          />
        )}

        {result.data && (
          <PaginationControls
            total={result.data.total}
            limit={result.data.limit}
            offset={result.data.offset}
            basePath="/dashboard/encounters"
            extraParams={{ status_filter: activeStatus || undefined }}
          />
        )}
      </div>
      </div>
    </div>
  );
}
