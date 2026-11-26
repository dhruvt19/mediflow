import { Plus, Search, Users } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { Avatar } from "@/components/ui/Avatar";
import { Button, buttonClasses } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { apiGet } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { Page as ApiPage, Patient } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function PatientsPage({
  searchParams,
}: {
  searchParams: Promise<{ search?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { search, offset: offsetParam } = await searchParams;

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

  const offset = Number(offsetParam ?? 0) || 0;
  const result = await apiGet<ApiPage<Patient>>("/api/v1/patients", {
    search,
    limit: PAGE_SIZE,
    offset,
  });

  const patients = result.data?.items ?? [];

  return (
    <div className="page-content">
      <PageHeader
        icon={Users}
        title="Patients"
        description={result.data ? `${result.data.total} on record` : undefined}
        actions={
          <Link href="/dashboard/patients/new" className={buttonClasses({})}>
            <Plus size={15} aria-hidden="true" />
            New patient
          </Link>
        }
      />

      <form className="filter-bar" method="GET" role="search" aria-label="Search patients">
        <input
          type="search"
          name="search"
          placeholder="Search by name"
          defaultValue={search ?? ""}
          aria-label="Search by name"
        />
        <Button type="submit" variant="secondary">
          <Search size={14} aria-hidden="true" />
          Search
        </Button>
      </form>

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && patients.length === 0 && (
        <EmptyState
          title={search ? `No patients match “${search}”` : "No patients on record"}
          body={
            search
              ? "Check the spelling, or register the patient if they are new."
              : "Register the first patient to start building the directory."
          }
          action={
            <Link href="/dashboard/patients/new" className={buttonClasses({ variant: "secondary" })}>
              New patient
            </Link>
          }
        />
      )}

      {patients.length > 0 && (
        <DataTable
          label="Patients"
          columns={[
            { key: "name", header: "Name" },
            { key: "dob", header: "Date of birth" },
            { key: "sex", header: "Sex" },
            { key: "phone", header: "Phone" },
            { key: "added", header: "Added" },
          ]}
          rows={patients}
          rowKey={(patient) => patient.id}
          renderRow={(patient) => [
            <Link key="n" href={`/dashboard/patients/${patient.id}`} className="person">
              <Avatar name={`${patient.first_name} ${patient.last_name}`} />
              <span>
                {patient.last_name}, {patient.first_name}
              </span>
            </Link>,
            patient.date_of_birth,
            <span key="s" className="capitalize">
              {patient.sex}
            </span>,
            patient.phone_number,
            <span key="a" className="cell-muted">
              {formatDate(patient.created_at)}
            </span>,
          ]}
        />
      )}

      {result.data && (
        <PaginationControls
          total={result.data.total}
          limit={result.data.limit}
          offset={result.data.offset}
          basePath="/dashboard/patients"
          extraParams={{ search }}
        />
      )}
    </div>
  );
}
