import { ClipboardList } from "lucide-react";
import { redirect } from "next/navigation";

import { IntakeStartForm } from "@/components/IntakeStartForm";
import { PageHeader } from "@/components/layout/PageHeader";
import { getCurrentUser } from "@/lib/session";

export default async function IntakeStartPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  return (
    <div className="page">
      <PageHeader
        icon={ClipboardList}
        title="Appointment & patient intake"
        description="Identify the patient, capture what they are reporting, and answer the follow-up questions one at a time. This collects information for the clinician — it does not diagnose."
      />
      <IntakeStartForm />
    </div>
  );
}
