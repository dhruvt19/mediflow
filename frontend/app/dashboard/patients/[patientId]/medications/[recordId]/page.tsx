import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { MedicationRecordForm } from "@/components/MedicationRecordForm";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { belongsToPatient } from "@/lib/record-ownership";
import { getCurrentUser } from "@/lib/session";
import type { MedicationRecord, Patient } from "@/lib/types";

export default async function MedicationRecordPage({
  params,
}: {
  params: Promise<{ patientId: string; recordId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId, recordId } = await params;
  const [patientResult, recordResult] = await Promise.all([
    apiGet<Patient>(`/api/v1/patients/${patientId}`),
    apiGet<MedicationRecord>(`/api/v1/medication-records/${recordId}`),
  ]);

  if (patientResult.status === 404 || recordResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data || !recordResult.ok || !recordResult.data) {
    return (
      <main className="page">
        <ErrorBanner
          message={
            patientResult.error?.message ?? recordResult.error?.message ?? "Failed to load record."
          }
        />
      </main>
    );
  }

  const patient = patientResult.data;
  const record = recordResult.data;
  if (!belongsToPatient(record, patient)) notFound();

  return (
    <main className="page">
      <Link href={`/dashboard/patients/${patient.id}/medications`} className="back-link">
        &larr; Medication history
      </Link>

      <div className="page-header">
        <div>
          <h1>{record.name}</h1>
          <p className="muted">
            {record.strength ?? "Strength not recorded"} &middot;{" "}
            <StatusBadge status={record.status} />
          </p>
        </div>
      </div>

      <PatientSectionNav patientId={patient.id} current="medications" />

      <section className="card">
        <h2>As recorded</h2>
        <dl>
          <dt>Dose</dt>
          <dd>{record.dose ?? "—"}</dd>
          <dt>Route</dt>
          <dd>{record.route ?? "—"}</dd>
          <dt>Frequency</dt>
          <dd>{record.frequency ?? "—"}</dd>
          <dt>Indication</dt>
          <dd>{record.indication ?? "—"}</dd>
          <dt>Started</dt>
          <dd>{formatDate(record.start_date)}</dd>
          <dt>Ended</dt>
          <dd>{formatDate(record.end_date)}</dd>
          <dt>Notes</dt>
          <dd>{record.notes ?? "—"}</dd>
        </dl>
        <p className="field-hint">
          Recorded {formatDate(record.created_at)}. Dates the source did not record are shown as
          blank rather than guessed.
        </p>
      </section>

      <section>
        <div className="section-title">
          <h2>Correct this entry</h2>
        </div>
        <p className="muted">
          A correction updates this one entry. Restarting a medication stays on the same line so
          the history reads as one medication, not several.
        </p>
        <MedicationRecordForm patientId={patient.id} record={record} />
      </section>
    </main>
  );
}
