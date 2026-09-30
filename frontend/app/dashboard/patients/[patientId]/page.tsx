import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Encounter, Page as ApiPage, Patient } from "@/lib/types";

export default async function PatientDetailPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const patientResult = await apiGet<Patient>(`/api/v1/patients/${patientId}`);

  if (patientResult.status === 404) {
    notFound();
  }

  if (!patientResult.ok || !patientResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </main>
    );
  }

  const patient = patientResult.data;
  const encountersResult = await apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
    patient_id: patient.id,
    limit: 50,
  });

  return (
    <main className="page-wide">
      <Link href="/dashboard/patients" className="back-link">
        &larr; All patients
      </Link>

      <div className="page-header">
        <div>
          <h1>
            {patient.last_name}, {patient.first_name}
          </h1>
          <p className="muted">
            DOB {patient.date_of_birth} &middot; {patient.sex}
          </p>
        </div>
        {user.role === "admin" && (
          <div className="button-row">
            <Link href={`/dashboard/patients/${patient.id}/edit`} className="button secondary">
              Edit
            </Link>
            <Link href={`/dashboard/encounters/new?patientId=${patient.id}`} className="button">
              New encounter
            </Link>
          </div>
        )}
      </div>

      <PatientSectionNav patientId={patient.id} current="overview" />

      <section className="card">
        <h2>Contact</h2>
        <dl>
          <dt>Phone</dt>
          <dd>{patient.phone_number}</dd>
          <dt>Email</dt>
          <dd>{patient.email ?? "—"}</dd>
          <dt>Address</dt>
          <dd>{patient.address ?? "—"}</dd>
        </dl>
      </section>

      <section>
        <div className="section-title">
          <h2>Encounters</h2>
        </div>
        <ErrorBanner message={encountersResult.error?.message ?? null} />
        {encountersResult.data && encountersResult.data.items.length === 0 && (
          <p className="empty-state">No encounters yet.</p>
        )}
        {encountersResult.data && encountersResult.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Reason</th>
                <th>Status</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {encountersResult.data.items.map((encounter) => (
                <tr key={encounter.id}>
                  <td>
                    <Link href={`/dashboard/encounters/${encounter.id}`}>{encounter.reason}</Link>
                  </td>
                  <td>
                    <StatusBadge status={encounter.status} />
                  </td>
                  <td>{new Date(encounter.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
