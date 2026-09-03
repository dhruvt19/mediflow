import { notFound, redirect } from "next/navigation";

import { PatientForm } from "@/components/PatientForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Patient } from "@/lib/types";

export default async function EditPatientPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/patients");

  const { patientId } = await params;
  const result = await apiGet<Patient>(`/api/v1/patients/${patientId}`);

  if (result.status === 404) {
    notFound();
  }
  if (!result.data) {
    redirect("/dashboard/patients");
  }

  return (
    <main className="page">
      <h1>Edit patient</h1>
      <PatientForm mode="edit" patient={result.data} />
    </main>
  );
}
