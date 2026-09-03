import { redirect } from "next/navigation";

import { PatientForm } from "@/components/PatientForm";
import { getCurrentUser } from "@/lib/session";

export default async function NewPatientPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/patients");

  return (
    <main className="page">
      <h1>New patient</h1>
      <PatientForm mode="create" />
    </main>
  );
}
