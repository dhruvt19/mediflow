import { ArrowLeft, UserPen } from "lucide-react";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { PageHeader } from "@/components/layout/PageHeader";
import { PatientForm } from "@/components/PatientForm";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Patient } from "@/lib/types";

export const metadata = { title: "Edit patient" };

export default async function EditPatientPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/patients");

  const { patientId } = await params;
  const result = await apiGet<Patient>(`/api/v1/patients/${patientId}`);

  if (result.status === 404) {
    notFound();
  }
  if (!result.data) {
    redirect("/dashboard/patients");
  }

  const patient = result.data;
  const recordHref = `/dashboard/patients/${patient.id}`;

  return (
    <div className="page-content page-form">
      <Link href={recordHref} className="back-link">
        <ArrowLeft size={13} aria-hidden="true" />
        {patient.last_name}, {patient.first_name}
      </Link>
      <PageHeader
        icon={UserPen}
        title="Edit patient"
        description={`Update ${patient.first_name} ${patient.last_name}'s demographics and contact details.`}
      />
      <div className="card form-card">
        <PatientForm mode="edit" patient={patient} cancelHref={recordHref} />
      </div>
    </div>
  );
}
