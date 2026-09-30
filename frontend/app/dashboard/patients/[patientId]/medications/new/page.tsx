import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { MedicationRecordForm } from "@/components/MedicationRecordForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Patient } from "@/lib/types";

export default async function NewMedicationRecordPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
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

  return (
    <main className="page">
      <Link
        href={`/dashboard/patients/${patient.id}/medications`}
        className="back-link"
      >
        &larr; Medication history
      </Link>
      <h1>Add a medication entry</h1>
      <p className="muted">
        Recording what has been asserted, not prescribing. Only the name is required.
      </p>
      <MedicationRecordForm patientId={patient.id} />
    </main>
  );
}
