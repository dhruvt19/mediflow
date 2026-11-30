import { redirect } from "next/navigation";

import { AppointmentForm } from "@/components/AppointmentForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient, UserSummary } from "@/lib/types";

export default async function NewAppointmentPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/appointments");

  const [patientsResult, doctorsResult] = await Promise.all([
    // Capped at 100 by the backend pagination contract - see encounters/new.
    // The first page only seeds the searchable pickers (AUD-033).
    apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 20 }),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 20 }),
  ]);

  return (
    <main className="page">
      <h1>New appointment</h1>
      <AppointmentForm
        patients={patientsResult.data?.items ?? []}
        doctors={doctorsResult.data?.items ?? []}
      />
    </main>
  );
}
