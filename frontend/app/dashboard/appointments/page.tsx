import { CalendarDays, Plus } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PaginationControls } from "@/components/PaginationControls";
import { buttonClasses } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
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
    <div className="page-content">
      <PageHeader
        icon={CalendarDays}
        title="Appointments"
        description={
          <>
            {user.role === "doctor" ? "Your appointments" : "All appointments"} &middot;{" "}
            {result.data?.total ?? 0} total
          </>
        }
        actions={
          user.role === "admin" && (
            <Link href="/dashboard/appointments/new" className={buttonClasses({})}>
              <Plus size={15} aria-hidden="true" />
              New appointment
            </Link>
          )
        }
      />

      <ErrorBanner message={result.error?.message ?? null} />

      {result.data && result.data.items.length === 0 && (
        <EmptyState
          icon={CalendarDays}
          title="No appointments found"
          body="Scheduled appointments will appear here."
        />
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
    </div>
  );
}
