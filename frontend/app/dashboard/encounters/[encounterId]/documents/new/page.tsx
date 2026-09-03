import { notFound, redirect } from "next/navigation";

import { NewClinicalDocumentForm } from "@/components/NewClinicalDocumentForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Encounter } from "@/lib/types";

export default async function NewClinicalDocumentPage({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "doctor") redirect("/dashboard/encounters");

  const { encounterId } = await params;
  const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${encounterId}`);
  if (encounterResult.status === 404) notFound();

  return (
    <main className="page">
      <h1>New clinical document</h1>
      <NewClinicalDocumentForm encounterId={encounterId} />
    </main>
  );
}
