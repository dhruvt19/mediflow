import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { PatientFileDeleteButton } from "@/components/PatientFileDeleteButton";
import { PatientFileUploadForm } from "@/components/PatientFileUploadForm";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { apiGet } from "@/lib/api";
import { formatDateTime, formatFileSize } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient, PatientFile } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function PatientFilesPage({
  params,
  searchParams,
}: {
  params: Promise<{ patientId: string }>;
  searchParams: Promise<{ offset?: string; category?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const { offset: offsetParam, category } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;

  const patientResult = await apiGet<Patient>(`/api/v1/patients/${patientId}`);
  if (patientResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </main>
    );
  }

  const patient = patientResult.data;
  const result = await apiGet<ApiPage<PatientFile>>(`/api/v1/patients/${patient.id}/files`, {
    category,
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <Link href={`/dashboard/patients/${patient.id}`} className="back-link">
        &larr; {patient.last_name}, {patient.first_name}
      </Link>

      <div className="page-header">
        <div>
          <h1>Files</h1>
          <p className="muted">
            Attachments on this patient&apos;s record. What is uploaded is stored as-is and never
            interpreted as clinical information.
          </p>
        </div>
      </div>

      <PatientSectionNav patientId={patient.id} current="files" />

      <section className="card">
        <h2>Attach a file</h2>
        <PatientFileUploadForm patientId={patient.id} />
      </section>

      <section>
        <div className="section-title">
          <h2>Attachments</h2>
        </div>
        <ErrorBanner message={result.error?.message ?? null} />
        {result.data && result.data.items.length === 0 && (
          <p className="empty-state">No files attached.</p>
        )}
        {result.data && result.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>File</th>
                <th>Category</th>
                <th>Size</th>
                <th>Uploaded</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {result.data.items.map((file) => (
                <tr key={file.id}>
                  <td>
                    <a href={`/api/patient-files/${file.id}/content`} download>
                      {file.original_filename}
                    </a>
                    {file.description && (
                      <div className="field-hint">{file.description}</div>
                    )}
                  </td>
                  <td>{file.category.replace(/_/g, " ")}</td>
                  <td>{formatFileSize(file.size_bytes)}</td>
                  <td>{formatDateTime(file.created_at)}</td>
                  <td>{user.role === "admin" && <PatientFileDeleteButton file={file} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {result.data && (
        <PaginationControls
          total={result.data.total}
          limit={result.data.limit}
          offset={result.data.offset}
          basePath={`/dashboard/patients/${patient.id}/files`}
          extraParams={{ category }}
        />
      )}
    </main>
  );
}
