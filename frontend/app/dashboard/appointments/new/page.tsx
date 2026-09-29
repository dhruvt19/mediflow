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
    apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 100 }),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 100 }),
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
