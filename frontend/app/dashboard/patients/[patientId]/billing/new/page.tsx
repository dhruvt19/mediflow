import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { InvoiceCreateForm } from "@/components/InvoiceCreateForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Patient } from "@/lib/types";

export default async function NewInvoicePage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/patients");

  const { patientId } = await params;
  const patientResult = await apiGet<Patient>(`/api/v1/patients/${patientId}`);
  if (patientResult.status === 404) notFound();
  if (!patientResult.ok || !patientResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </main>
    );
  }

  const patient = patientResult.data;

  return (
    <main className="page">
      <Link href={`/dashboard/patients/${patient.id}/billing`} className="back-link">
        &larr; Billing
      </Link>
      <h1>New invoice</h1>
      <p className="muted">
        The invoice is created as a draft with the lines below. The total and balance are computed
        for you — they are never entered.
      </p>
      <InvoiceCreateForm patientId={patient.id} />
    </main>
  );
}
