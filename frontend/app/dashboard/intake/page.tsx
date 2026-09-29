import { redirect } from "next/navigation";

import { IntakeStartForm } from "@/components/IntakeStartForm";
import { getCurrentUser } from "@/lib/session";

export default async function IntakeStartPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  return (
    <main className="page">
      <h1>Appointment &amp; patient intake</h1>
      <p className="muted">
        Identify the patient, capture what they are reporting, and answer the
        follow-up questions one at a time. This collects information for the
        clinician - it does not diagnose.
      </p>
      <IntakeStartForm />
    </main>
  );
}
