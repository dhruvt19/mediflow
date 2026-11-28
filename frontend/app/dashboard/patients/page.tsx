import { UserPlus, Users } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PatientsTable, type PatientRow } from "@/components/tables/PatientsTable";
import { buttonClasses } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { apiGet } from "@/lib/api";
import { formatAge, formatDate } from "@/lib/format";
import { parseListParams } from "@/lib/list-params";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient } from "@/lib/types";

export default async function PatientsPage({
  searchParams,
}: {
  searchParams: Promise<{ search?: string; limit?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  // The patient directory and search are admin-only server-side; doctors
  // reach patient records through their assigned encounters instead.
  if (user.role !== "admin") {
    return (
      <div className="page-content">
        <PageHeader icon={Users} title="Patients" />
        <EmptyState
          title="The patient directory is limited to administrators"
          body="Open one of your assigned encounters to view the patient record attached to it."
          action={
            <Link href="/dashboard/encounters" className={buttonClasses({ variant: "secondary" })}>
              Go to encounters
            </Link>
          }
        />
      </div>
    );
  }

  const raw = await searchParams;
  const search = raw.search?.trim() ?? "";
  const { limit, offset } = parseListParams(raw);
  const result = await apiGet<ApiPage<Patient>>("/api/v1/patients", {
    search: search || undefined,
    limit,
    offset,
  });

  const rows: PatientRow[] = (result.data?.items ?? []).map((patient) => ({
    id: patient.id,
    name: `${patient.last_name}, ${patient.first_name}`,
    fullName: `${patient.first_name} ${patient.last_name}`,
    dateOfBirth: patient.date_of_birth,
    age: formatAge(patient.date_of_birth),
    sex: patient.sex,
    phone: patient.phone_number,
    email: patient.email,
    addedAt: patient.created_at,
    addedLabel: formatDate(patient.created_at),
  }));

  return (
    <div className="page-content page-fill">
      <PageHeader
        icon={Users}
        title="Patients"
        description={result.data ? `${result.data.total} on record` : undefined}
        actions={
          <Link href="/dashboard/patients/new" className={buttonClasses({})}>
            <UserPlus size={15} aria-hidden="true" />
            Add patient
          </Link>
        }
      />

      <ErrorBanner message={result.error?.message ?? null} />

      <PatientsTable
        rows={rows}
        total={result.data?.total ?? 0}
        limit={limit}
        offset={offset}
        search={search}
      />
    </div>
  );
}
