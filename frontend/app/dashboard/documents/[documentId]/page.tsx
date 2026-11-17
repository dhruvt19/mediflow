import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ClinicalDocumentWorkspace } from "@/components/ClinicalDocumentWorkspace";
import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { ClinicalDocument, Encounter, Patient } from "@/lib/types";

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
      <div className="page-content">
        <ErrorBanner message={documentResult.error?.message ?? "Failed to load document."} />
      </div>
    );
  }

  const document = documentResult.data;

  // The encounter is needed anyway for context; it also carries
  // `assigned_doctor_id`, which lets the page gate action controls on the
  // exact rule the backend enforces (assigned doctor only) instead of
  // rendering buttons that would only fail.
  const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${document.encounter_id}`);
  const encounter = encounterResult.ok ? encounterResult.data : null;

  const patientResult = encounter
    ? await apiGet<Patient>(`/api/v1/patients/${encounter.patient_id}`)
    : null;
  const patient = patientResult?.ok ? patientResult.data : null;

  const canAct =
    user.role === "doctor" && encounter !== null && user.id === encounter.assigned_doctor_id;

  return (
    <div className="page-content">
      <PageHeader
        title={document.document_type.replace(/_/g, " ")}
        description={
          <>
            Clinical document · <span className="mono">v{document.version}</span>
          </>
        }
        actions={
          encounter ? (
            <Link href={`/dashboard/encounters/${encounter.id}`}>Back to encounter</Link>
          ) : undefined
        }
      />

      <div className="record-head" aria-label="Document context">
        <div className="record-meta">
          {patient && encounter && (
            <span>
              Patient{" "}
              <Link href={`/dashboard/patients/${patient.id}`}>
                {patient.last_name}, {patient.first_name}
              </Link>
            </span>
          )}
          {encounter && (
            <span>
              Encounter{" "}
              <Link href={`/dashboard/encounters/${encounter.id}`}>{encounter.reason}</Link>
            </span>
          )}
          <span className="mono" title={`Document ${document.id}`}>
            DOC {document.id.slice(0, 8)}
          </span>
        </div>
      </div>

      <ClinicalDocumentWorkspace document={document} canAct={canAct} />
    </div>
  );
}
