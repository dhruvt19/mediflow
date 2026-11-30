import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { belongsToPatient } from "@/lib/record-ownership";
import { getCurrentUser } from "@/lib/session";
import type { CounsellingSession, Patient } from "@/lib/types";

export default async function CounsellingSessionPage({
  params,
}: {
  params: Promise<{ patientId: string; sessionId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId, sessionId } = await params;
  const [patientResult, sessionResult] = await Promise.all([
    apiGet<Patient>(`/api/v1/patients/${patientId}`),
    apiGet<CounsellingSession>(`/api/v1/counselling-sessions/${sessionId}`),
  ]);

  if (patientResult.status === 404 || sessionResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data || !sessionResult.ok || !sessionResult.data) {
    return (
      <main className="page">
        <ErrorBanner
          message={
            patientResult.error?.message ??
            sessionResult.error?.message ??
            "Failed to load the session."
          }
        />
      </main>
    );
  }

  const patient = patientResult.data;
  const session = sessionResult.data;
  if (!belongsToPatient(session, patient)) notFound();

  return (
    <main className="page">
      <Link href={`/dashboard/patients/${patient.id}/counselling`} className="back-link">
        &larr; Counselling history
      </Link>

      <div className="page-header">
        <div>
          <h1>{session.topic}</h1>
          <p className="muted">
            {formatDateTime(session.session_date)} &middot;{" "}
            {session.category.replace(/_/g, " ")} &middot; {session.format.replace(/_/g, " ")}
          </p>
        </div>
      </div>

      <PatientSectionNav patientId={patient.id} current="counselling" />

      <section className="card">
        <h2>What was discussed</h2>
        <p>{session.summary}</p>
        <dl>
          <dt>Observed understanding</dt>
          <dd>
            <StatusBadge status={session.understanding} />
          </dd>
          <dt>Duration</dt>
          <dd>{session.duration_minutes ? `${session.duration_minutes} minutes` : "—"}</dd>
          <dt>Materials provided</dt>
          <dd>{session.materials_provided ?? "—"}</dd>
          <dt>Follow-up needed</dt>
          <dd>
            {session.follow_up_required ? session.follow_up_notes ?? "Yes" : "No"}
          </dd>
        </dl>
        <p className="field-hint">
          Recorded {formatDateTime(session.created_at)}. Understanding is what the counsellor
          observed — it is never derived from anything else in the record.
        </p>
      </section>
    </main>
  );
}
