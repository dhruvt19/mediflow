import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { MedicationRecord, Page as ApiPage, Patient } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function MedicationHistoryPage({
  params,
  searchParams,
}: {
  params: Promise<{ patientId: string }>;
  searchParams: Promise<{ offset?: string; medication_status?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const { offset: offsetParam, medication_status: statusParam } = await searchParams;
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
  const result = await apiGet<ApiPage<MedicationRecord>>("/api/v1/medication-records", {
    patient_id: patient.id,
    medication_status: statusParam,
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
          <h1>Medication history</h1>
          <p className="muted">
            What the record asserts about this patient&apos;s medications over time. This is a
            history, not a prescription.
          </p>
        </div>
        <Link href={`/dashboard/patients/${patient.id}/medications/new`} className="button">
          Add entry
        </Link>
      </div>

      <PatientSectionNav patientId={patient.id} current="medications" />

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No medication entries recorded.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Medication</th>
              <th>Dose</th>
              <th>Frequency</th>
              <th>Status</th>
              <th>Started</th>
              <th>Ended</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((record) => (
              <tr key={record.id}>
                <td>
                  <Link href={`/dashboard/patients/${patient.id}/medications/${record.id}`}>
                    {record.name}
                  </Link>
                  {record.strength && <span className="field-hint"> {record.strength}</span>}
                </td>
                <td>{record.dose ?? "—"}</td>
                <td>{record.frequency ?? "—"}</td>
                <td>
                  <StatusBadge status={record.status} />
                </td>
                <td>{formatDate(record.start_date)}</td>
                <td>{formatDate(record.end_date)}</td>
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
          basePath={`/dashboard/patients/${patient.id}/medications`}
          extraParams={{ medication_status: statusParam }}
        />
      )}
    </main>
  );
}
