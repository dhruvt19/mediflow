import { notFound, redirect } from "next/navigation";

import { IntakeForm } from "@/components/IntakeForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Encounter } from "@/lib/types";

export default async function NewIntakePage({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/encounters");

  const { encounterId } = await params;
  const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${encounterId}`);
  if (encounterResult.status === 404) notFound();

  return (
    <main className="page">
      <h1>Record intake</h1>
      <IntakeForm encounterId={encounterId} mode="create" />
    </main>
  );
}
