import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { CounsellingSessionForm } from "@/components/CounsellingSessionForm";
import { ErrorBanner } from "@/components/ErrorBanner";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient, UserSummary } from "@/lib/types";
export default async function NewCounsellingSessionPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const [patientResult, cliniciansResult] = await Promise.all([
    apiGet<Patient>(`/api/v1/patients/${patientId}`),
    apiGet<ApiPage<UserSummary>>("/api/v1/users", { limit: 100 }),
  ]);

  if (patientResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </main>
    );
  }

  const patient = patientResult.data;
  // The user directory is admin-only. A doctor recording a session almost
  // always counsels the patient themselves, so the fallback is the signed-in
  // user alone rather than a fabricated roster.
  const directory =
    cliniciansResult.ok && cliniciansResult.data ? cliniciansResult.data.items : [];
  const clinicians = directory.some((item) => item.id === user.id)
    ? directory.map((item) => ({ id: item.id, full_name: item.full_name }))
    : [{ id: user.id, full_name: user.full_name }];

  return (
    <main className="page">
      <Link href={`/dashboard/patients/${patient.id}/counselling`} className="back-link">
        &larr; Counselling history
      </Link>
      <h1>Record a counselling session</h1>
      <p className="muted">
        The counsellor and the person recording it are separate fields — they are frequently not
        the same person.
      </p>
      <CounsellingSessionForm
        patientId={patient.id}
        clinicians={clinicians}
        currentUserId={user.id}
      />
    </main>
  );
}
