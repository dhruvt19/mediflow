import { redirect } from "next/navigation";

import { EncounterForm } from "@/components/EncounterForm";
import { ErrorBanner } from "@/components/ErrorBanner";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient, UserSummary } from "@/lib/types";

export default async function NewEncounterPage({
  searchParams,
}: {
  searchParams: Promise<{ patientId?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/encounters");

  const { patientId } = await searchParams;

  const [patientsResult, doctorsResult, preselected] = await Promise.all([
    // The first page only seeds the pickers; they search the backend as the
    // user types, so any patient or doctor can be chosen (AUD-033).
    apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 20 }),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 20 }),
    // A patient preselected from their record may not be on the first page.
    patientId ? apiGet<Patient>(`/api/v1/patients/${patientId}`) : Promise.resolve(null),
  ]);
  const firstPage = patientsResult.data?.items ?? [];
  const patients =
    preselected?.data && !firstPage.some((patient) => patient.id === preselected.data?.id)
      ? [preselected.data, ...firstPage]
      : firstPage;

  const listError =
    patientsResult.error?.message ??
    doctorsResult.error?.message ??
    (!patientsResult.ok ? "Failed to load patients." : null);

  return (
    <main className="page">
      <h1>New encounter</h1>
      <ErrorBanner message={listError} />
      <EncounterForm
        patients={patients}
        doctors={doctorsResult.data?.items ?? []}
        initialPatientId={patientId}
      />
    </main>
  );
}
