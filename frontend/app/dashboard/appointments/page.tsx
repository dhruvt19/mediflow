import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PaginationControls } from "@/components/PaginationControls";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Appointment, Page as ApiPage } from "@/lib/types";

const PAGE_SIZE = 20;

export default async function AppointmentsPage({
  searchParams,
}: {
  searchParams: Promise<{ offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { offset: offsetParam } = await searchParams;
  const offset = Number(offsetParam ?? 0) || 0;

  const result = await apiGet<ApiPage<Appointment>>("/api/v1/appointments", {
    limit: PAGE_SIZE,
    offset,
  });

  return (
    <main className="page-wide">
      <div className="page-header">
        <div>
          <h1>Appointments</h1>
          <p className="muted">
            {user.role === "doctor" ? "Your appointments" : "All appointments"} &middot;{" "}
            {result.data?.total ?? 0} total
          </p>
        </div>
        {user.role === "admin" && (
          <Link href="/dashboard/appointments/new" className="button">
            New appointment
          </Link>
        )}
      </div>

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <p className="empty-state">No appointments found.</p>
      )}

      {result.data && result.data.items.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Reason</th>
              <th>Start</th>
              <th>End</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {result.data.items.map((appointment) => (
              <tr key={appointment.id}>
                <td>
                  <Link href={`/dashboard/appointments/${appointment.id}`}>
                    {appointment.reason}
                  </Link>
                </td>
                <td>{new Date(appointment.scheduled_start).toLocaleString()}</td>
                <td>{new Date(appointment.scheduled_end).toLocaleString()}</td>
                <td>
                  <StatusBadge status={appointment.status} />
                </td>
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
          basePath="/dashboard/appointments"
        />
      )}
    </main>
  );
}
