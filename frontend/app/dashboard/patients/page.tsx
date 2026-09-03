import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { apiGet } from "@/lib/api";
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

  if (user.role !== "admin") {
    return (
      <main className="page-wide">
        <h1>Patients</h1>
        <p className="muted">
          Doctors can view a patient&apos;s details from one of their assigned encounters.
          The full patient directory and search are available to administrators.
        </p>
      </main>
    );
  }

  const offset = Number(offsetParam ?? 0) || 0;
  const result = await apiGet<ApiPage<Patient>>("/api/v1/patients", {
    search,
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <div className="page-header">
        <div>
          <h1>Patients</h1>
          <p className="muted">{result.data?.total ?? 0} total</p>
        </div>
        <Link href="/dashboard/patients/new" className="button">
          New patient
        </Link>
      </div>

      <form className="filter-bar" method="GET">
        <input
          type="search"
          name="search"
          placeholder="Search by name"
          defaultValue={search ?? ""}
        />
        <button type="submit" className="secondary">
          Search
        </button>
      </form>

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No patients found.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Date of birth</th>
              <th>Phone</th>
              <th>Sex</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((patient) => (
              <tr key={patient.id}>
                <td>
                  <Link href={`/dashboard/patients/${patient.id}`}>
                    {patient.last_name}, {patient.first_name}
                  </Link>
                </td>
                <td>{patient.date_of_birth}</td>
                <td>{patient.phone_number}</td>
                <td>{patient.sex}</td>
              </tr>
            ))}
          </tbody>
        </table>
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
    </main>
  );
}
