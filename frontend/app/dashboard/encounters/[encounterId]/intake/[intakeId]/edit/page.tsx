import { notFound, redirect } from "next/navigation";

import { IntakeForm } from "@/components/IntakeForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { IntakeRecord } from "@/lib/types";

export default async function EditIntakePage({
  params,
}: {
  params: Promise<{ encounterId: string; intakeId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/encounters");

  const { encounterId, intakeId } = await params;
  const result = await apiGet<IntakeRecord>(
    `/api/v1/encounters/${encounterId}/intake-records/${intakeId}`
  );
  if (result.status === 404) notFound();
  if (!result.data) redirect(`/dashboard/encounters/${encounterId}`);

  return (
    <main className="page">
      <h1>Edit intake</h1>
      <IntakeForm encounterId={encounterId} mode="edit" intake={result.data} />
    </main>
  );
}
