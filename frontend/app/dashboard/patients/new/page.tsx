import { ArrowLeft, UserPlus } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/layout/PageHeader";
import { PatientForm } from "@/components/PatientForm";
import { getCurrentUser } from "@/lib/session";

export const metadata = { title: "Add patient" };

/** Dedicated full page for registering a new patient (admin only). */
export default async function NewPatientPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login");
  if (user.role !== "admin") redirect("/dashboard/patients");

  return (
    <div className="page-content page-form">
      <Link href="/dashboard/patients" className="back-link">
        <ArrowLeft size={13} aria-hidden="true" />
        Patients
      </Link>
      <PageHeader
        icon={UserPlus}
        title="Add patient"
        description="Register a patient in the directory. Fields marked * are required; the record can be edited later."
      />
      <div className="card form-card">
        <PatientForm mode="create" cancelHref="/dashboard/patients" />
      </div>
    </div>
  );
}
