import { FileCheck } from "lucide-react";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { DocumentsTable, type DocumentRow } from "@/components/tables/DocumentsTable";
import { StatusTabs } from "@/components/tables/StatusTabs";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { parseListParams } from "@/lib/list-params";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type {
  ClinicalDocument,
  ClinicalDocumentStatus,
  Encounter,
  Page as ApiPage,
} from "@/lib/types";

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
  searchParams: Promise<{ status_filter?: string; limit?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const raw = await searchParams;
  const { limit, offset } = parseListParams(raw);
  const activeStatus = STATUS_TABS.some((tab) => tab.value === raw.status_filter)
    ? (raw.status_filter as ClinicalDocumentStatus | "")
    : "pending_review";

  const result = await apiGet<ApiPage<ClinicalDocument>>("/api/v1/clinical-documents", {
    status_filter: activeStatus || undefined,
    limit,
    offset,
  });

  const documents = result.data?.items ?? [];

  // Queue rows need the patient name, which resolves through the
  // document's encounter. Bounded by the page size.
  const encounterIds = [...new Set(documents.map((document) => document.encounter_id))];
  const encounterEntries = await Promise.all(
    encounterIds.map(async (id) => {
      const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${id}`);
      return encounterResult.ok && encounterResult.data
        ? ([id, encounterResult.data] as const)
        : null;
    }),
  );
  const encounters = new Map(
    encounterEntries.filter((entry): entry is NonNullable<typeof entry> => entry !== null),
  );
  const patientNames = await resolvePatientNames(
    [...encounters.values()].map((encounter) => encounter.patient_id),
  );

  const rows: DocumentRow[] = documents.map((document) => {
    const encounter = encounters.get(document.encounter_id);
    return {
      id: document.id,
      typeLabel: document.document_type.replace(/_/g, " "),
      patientName: encounter ? (patientNames.get(encounter.patient_id) ?? null) : null,
      status: document.status,
      version: document.version,
      updatedAt: document.updated_at,
      updatedLabel: formatDateTime(document.updated_at),
    };
  });

  const isPendingView = activeStatus === "pending_review";

  return (
    <div className="page-content page-fill">
      <PageHeader
        icon={FileCheck}
        title="Document review"
        description={
          result.data
            ? `${user.role === "doctor" ? "Documents on your encounters" : "All documents"} · ${result.data.total} in this view`
            : undefined
        }
      />

      <StatusTabs
        basePath="/dashboard/documents"
        tabs={STATUS_TABS}
        active={activeStatus}
        limit={limit}
        emptyValueParam
      />

      <ErrorBanner message={result.error?.message ?? null} />

      <DocumentsTable
        rows={rows}
        total={result.data?.total ?? 0}
        limit={limit}
        offset={offset}
        emptyTitle={
          isPendingView
            ? "No documents awaiting review"
            : `No ${activeStatus.replace(/_/g, " ") || "matching"} documents`
        }
        emptyBody={
          isPendingView
            ? "Documents submitted for review will appear here, longest-waiting first."
            : "Documents in this state will appear here."
        }
      />
    </div>
  );
}
