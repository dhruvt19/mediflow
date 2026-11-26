import { FileCheck } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PaginationControls } from "@/components/PaginationControls";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type {
  ClinicalDocument,
  ClinicalDocumentStatus,
  Encounter,
  Page as ApiPage,
} from "@/lib/types";

const PAGE_SIZE = 20;

const STATUS_TABS: { value: ClinicalDocumentStatus | ""; label: string }[] = [
  { value: "pending_review", label: "Pending review" },
  { value: "drafted", label: "Drafted" },
  { value: "finalized", label: "Finalized" },
  { value: "rejected", label: "Rejected" },
  { value: "", label: "All" },
];

/**
 * The document review queue — cross-encounter, scoped server-side (a doctor
 * sees only documents on encounters assigned to them; admins see all).
 * Pending review is the default view and is ordered longest-waiting first.
 */
export default async function DocumentsPage({
  searchParams,
}: {
  searchParams: Promise<{ status_filter?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { status_filter: statusParam, offset: offsetParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;
  const activeStatus = STATUS_TABS.some((tab) => tab.value === statusParam)
    ? (statusParam as ClinicalDocumentStatus | "")
    : "pending_review";

  const result = await apiGet<ApiPage<ClinicalDocument>>("/api/v1/clinical-documents", {
    status_filter: activeStatus || undefined,
    limit: PAGE_SIZE,
    offset,
  });

  const documents = result.data?.items ?? [];

  // Queue rows need the encounter link and patient name; both resolve from
  // ids on the document. Bounded by the page size.
  const encounterIds = [...new Set(documents.map((document) => document.encounter_id))];
  const encounterEntries = await Promise.all(
    encounterIds.map(async (id) => {
      const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${id}`);
      return encounterResult.ok && encounterResult.data
        ? ([id, encounterResult.data] as const)
        : null;
    })
  );
  const encounters = new Map(
    encounterEntries.filter((entry): entry is NonNullable<typeof entry> => entry !== null)
  );
  const patientNames = await resolvePatientNames(
    [...encounters.values()].map((encounter) => encounter.patient_id)
  );

  return (
    <div className="page-content">
      <PageHeader
        icon={FileCheck}
        title="Document review"
        description={
          result.data
            ? `${user.role === "doctor" ? "Documents on your encounters" : "All documents"} · ${result.data.total} in this view`
            : undefined
        }
      />

      <div className="flow">
        <nav className="tabs" aria-label="Filter by status">
          {STATUS_TABS.map((tab) => (
            <Link
              key={tab.value}
              href={
                tab.value
                  ? `/dashboard/documents?status_filter=${tab.value}`
                  : "/dashboard/documents?status_filter="
              }
              aria-current={activeStatus === tab.value ? "page" : undefined}
            >
              {tab.label}
            </Link>
          ))}
        </nav>

        <div>
          <ErrorBanner message={result.error?.message ?? null} />

        {result.data && documents.length === 0 && (
          <EmptyState
            title={
              activeStatus === "pending_review"
                ? "No documents awaiting review"
                : `No ${activeStatus.replace(/_/g, " ") || "matching"} documents`
            }
            body={
              activeStatus === "pending_review"
                ? "Documents submitted for review will appear here, longest-waiting first."
                : "Documents in this state will appear here."
            }
          />
        )}

        {documents.length > 0 && (
          <DataTable
            label="Documents"
            columns={[
              { key: "type", header: "Type" },
              { key: "patient", header: "Patient" },
              { key: "status", header: "Status" },
              { key: "version", header: "Version" },
              { key: "updated", header: "Updated" },
            ]}
            rows={documents}
            rowKey={(document) => document.id}
            renderRow={(document) => {
              const encounter = encounters.get(document.encounter_id);
              const patientName = encounter
                ? patientNames.get(encounter.patient_id)
                : undefined;
              return [
                <Link key="t" href={`/dashboard/documents/${document.id}`}>
                  {document.document_type.replace(/_/g, " ")}
                </Link>,
                patientName ?? "—",
                <StatusBadge key="s" status={document.status} />,
                <span key="v" className="mono">
                  v{document.version}
                </span>,
                formatDateTime(document.updated_at),
              ];
            }}
          />
        )}

        {result.data && (
          <PaginationControls
            total={result.data.total}
            limit={result.data.limit}
            offset={result.data.offset}
            basePath="/dashboard/documents"
            extraParams={{ status_filter: activeStatus || undefined }}
          />
        )}
        </div>
      </div>
    </div>
  );
}
