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

  const [patientsResult, doctorsResult] = await Promise.all([
    // ``limit`` is capped at 100 by the backend's shared pagination contract
    // (``app/schemas/pagination.py::MAX_LIMIT``). Asking for more is a 422,
    // which previously left this dropdown silently empty.
    apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 100 }),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 100 }),
  ]);

  const listError =
    patientsResult.error?.message ??
    doctorsResult.error?.message ??
    (!patientsResult.ok ? "Failed to load patients." : null);

  return (
    <main className="page">
      <h1>New encounter</h1>
      <ErrorBanner message={listError} />
      <EncounterForm
        patients={patientsResult.data?.items ?? []}
        doctors={doctorsResult.data?.items ?? []}
        initialPatientId={patientId}
      />
    </main>
  );
}
