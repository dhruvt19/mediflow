import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ClinicalDocumentWorkspace } from "@/components/ClinicalDocumentWorkspace";
import { ErrorBanner } from "@/components/ErrorBanner";
import { StatusBadge } from "@/components/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { ClinicalDocument, Encounter } from "@/lib/types";

export default async function ClinicalDocumentPage({
  params,
}: {
  params: Promise<{ documentId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { documentId } = await params;
  const documentResult = await apiGet<ClinicalDocument>(`/api/v1/clinical-documents/${documentId}`);

  if (documentResult.status === 404) {
    notFound();
  }
  if (!documentResult.ok || !documentResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={documentResult.error?.message ?? "Failed to load document."} />
      </main>
    );
  }

  const document = documentResult.data;
  const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${document.encounter_id}`);

  return (
    <main className="page-wide">
      {encounterResult.data ? (
        <Link href={`/dashboard/encounters/${document.encounter_id}`} className="back-link">
          &larr; Back to encounter
        </Link>
      ) : null}

      <div className="page-header">
        <div>
          <h1>{document.document_type.replace(/_/g, " ")}</h1>
          <StatusBadge status={document.status} />
        </div>
      </div>

      <ClinicalDocumentWorkspace document={document} canAct={user.role === "doctor"} />
    </main>
  );
}
