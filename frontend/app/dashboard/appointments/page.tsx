import { CalendarDays, Plus } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { AppointmentsTable, type AppointmentRow } from "@/components/tables/AppointmentsTable";
import { buttonClasses } from "@/components/ui/Button";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { parseListParams } from "@/lib/list-params";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type { Appointment, Page as ApiPage } from "@/lib/types";

export default async function AppointmentsPage({
  searchParams,
}: {
  searchParams: Promise<{ limit?: string; offset?: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { limit, offset } = parseListParams(await searchParams);
  const result = await apiGet<ApiPage<Appointment>>("/api/v1/appointments", { limit, offset });

  const appointments = result.data?.items ?? [];
  const patientNames = await resolvePatientNames(
    appointments.map((appointment) => appointment.patient_id),
  );
  const rows: AppointmentRow[] = appointments.map((appointment) => ({
    id: appointment.id,
    patientName: patientNames.get(appointment.patient_id) ?? null,
    reason: appointment.reason,
    start: appointment.scheduled_start,
    startLabel: formatDateTime(appointment.scheduled_start),
    endLabel: formatDateTime(appointment.scheduled_end),
    status: appointment.status,
  }));

  return (
    <div className="page-content page-fill">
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

      <AppointmentsTable
        rows={rows}
        total={result.data?.total ?? 0}
        limit={limit}
        offset={offset}
      />
    </div>
  );
}
