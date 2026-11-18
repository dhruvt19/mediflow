import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { CounsellingSession, Page as ApiPage, Patient } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function CounsellingHistoryPage({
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
  const result = await apiGet<ApiPage<CounsellingSession>>("/api/v1/counselling-sessions", {
    patient_id: patient.id,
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
          <h1>Counselling history</h1>
          <p className="muted">
            What was discussed with this patient, and what was observed about their
            understanding. Nothing here is inferred.
          </p>
        </div>
        <Link href={`/dashboard/patients/${patient.id}/counselling/new`} className="button">
          Record a session
        </Link>
      </div>

      <PatientSectionNav patientId={patient.id} current="counselling" />

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No counselling sessions recorded.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Topic</th>
              <th>Category</th>
              <th>When</th>
              <th>Understanding</th>
              <th>Follow-up</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((session) => (
              <tr key={session.id}>
                <td>
                  <Link href={`/dashboard/patients/${patient.id}/counselling/${session.id}`}>
                    {session.topic}
                  </Link>
                  <div className="field-hint">{session.format.replace(/_/g, " ")}</div>
                </td>
                <td>{session.category.replace(/_/g, " ")}</td>
                <td>{formatDateTime(session.session_date)}</td>
                <td>
                  <StatusBadge status={session.understanding} />
                </td>
                <td>{session.follow_up_required ? "Yes" : "—"}</td>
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
          basePath={`/dashboard/patients/${patient.id}/counselling`}
          extraParams={{ category }}
        />
      )}
    </main>
  );
}
