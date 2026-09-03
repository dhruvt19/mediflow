import { redirect } from "next/navigation";

import { EncounterForm } from "@/components/EncounterForm";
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
    apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 200 }),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 200 }),
  ]);

  return (
    <main className="page">
      <h1>New encounter</h1>
      <EncounterForm
        patients={patientsResult.data?.items ?? []}
        doctors={doctorsResult.data?.items ?? []}
        initialPatientId={patientId}
      />
    </main>
  );
}
