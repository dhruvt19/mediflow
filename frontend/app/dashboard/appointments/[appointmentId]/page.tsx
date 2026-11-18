import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { AppointmentStatusActions } from "@/components/AppointmentStatusActions";
import { ErrorBanner } from "@/components/ErrorBanner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
import type { Appointment, Page as ApiPage, Patient, UserSummary } from "@/lib/types";

export default async function AppointmentDetailPage({
  params,
}: {
  params: Promise<{ appointmentId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { appointmentId } = await params;
  const appointmentResult = await apiGet<Appointment>(`/api/v1/appointments/${appointmentId}`);

  if (appointmentResult.status === 404) {
    notFound();
  }
  if (!appointmentResult.ok || !appointmentResult.data) {
    return (
      <main className="page">
        <ErrorBanner message={appointmentResult.error?.message ?? "Failed to load appointment."} />
      </main>
    );
  }

  const appointment = appointmentResult.data;

  // There is no GET /users/{id} endpoint (Phase 2 only added an admin-only
  // directory listing for populating dropdowns), so resolving the doctor's
  // display name is only possible for admins; a doctor viewing their own
  // appointment already knows who they are.
  const [patientResult, doctorsResult] = await Promise.all([
    apiGet<Patient>(`/api/v1/patients/${appointment.patient_id}`),
    user.role === "admin"
      ? apiGet<ApiPage<UserSummary>>("/api/v1/users", { role: "doctor", limit: 100 })
      : Promise.resolve(null),
  ]);

  const doctorName =
    user.id === appointment.doctor_id
      ? user.full_name
      : doctorsResult?.data?.items.find((doctor) => doctor.id === appointment.doctor_id)
          ?.full_name;

  return (
    <main className="page-wide">
      <Link href="/dashboard/appointments" className="back-link">
        &larr; All appointments
      </Link>

      <div className="page-header">
        <div>
          <h1>{appointment.reason}</h1>
          <StatusBadge status={appointment.status} />
        </div>
        {user.role === "admin" && (
          <AppointmentStatusActions appointmentId={appointment.id} status={appointment.status} />
        )}
      </div>

      <section className="card">
        <dl>
          <dt>Patient</dt>
          <dd>
            {patientResult.data ? (
              <Link href={`/dashboard/patients/${appointment.patient_id}`}>
                {patientResult.data.last_name}, {patientResult.data.first_name}
              </Link>
            ) : (
              "—"
            )}
          </dd>
          <dt>Doctor</dt>
          <dd>{doctorName ?? "—"}</dd>
          <dt>Start</dt>
          <dd>{new Date(appointment.scheduled_start).toLocaleString()}</dd>
          <dt>End</dt>
          <dd>{new Date(appointment.scheduled_end).toLocaleString()}</dd>
        </dl>
      </section>
    </main>
  );
}
