import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PatientIntakeWorkflow } from "@/components/PatientIntakeWorkflow";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { IntakeStateView } from "@/lib/types";

export default async function IntakeSessionPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { sessionId } = await params;
  const result = await apiGet<IntakeStateView>(`/api/v1/patient-intake/${sessionId}`);

  if (result.status === 404) {
    notFound();
  }

  if (!result.ok || !result.data) {
    return (
      <main className="page">
        <ErrorBanner message={result.error?.message ?? "Failed to load the intake session."} />
      </main>
    );
  }

  return (
    <main className="page-wide">
      <Link href="/dashboard/intake" className="back-link">
        &larr; New intake
      </Link>
      <div className="page-header">
        <h1>Patient intake</h1>
      </div>
      <PatientIntakeWorkflow sessionId={sessionId} initialView={result.data} canAttachVisit={user.role === "admin"} />
    </main>
  );
}
