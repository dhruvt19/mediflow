import Link from "next/link";

import { PageHeader } from "@/components/layout/PageHeader";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { buttonClasses } from "@/components/ui/Button";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { resolvePatientNames } from "@/lib/patient-names";
import { getCurrentUser } from "@/lib/session";
import type {
  Appointment,
  AuditEvent,
  Encounter,
  Page as ApiPage,
  Patient,
} from "@/lib/types";

const PANEL_SIZE = 6;

/**
 * Operational home: the work queues the signed-in user can act on right
 * now, built only from scoped list endpoints. There is no cross-encounter
 * document-review queue endpoint in the API, so none is shown.
 */
export default async function DashboardPage() {
  const user = await getCurrentUser();
  // The dashboard layout guarantees an authenticated user.
  if (!user) return null;

  const isAdmin = user.role === "admin";

  const [activeEncounters, scheduledEncounters, appointments, patients, auditEvents] =
    await Promise.all([
      apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
        status_filter: "in_progress",
        limit: PANEL_SIZE,
      }),
      apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
        status_filter: "scheduled",
        limit: PANEL_SIZE,
      }),
      apiGet<ApiPage<Appointment>>("/api/v1/appointments", { limit: PANEL_SIZE }),
      isAdmin
        ? apiGet<ApiPage<Patient>>("/api/v1/patients", { limit: 1 })
        : Promise.resolve(null),
      isAdmin
        ? apiGet<ApiPage<AuditEvent>>("/api/v1/audit-events", { limit: 8 })
        : Promise.resolve(null),
    ]);

  const encounterItems = [
    ...(activeEncounters.data?.items ?? []),
    ...(scheduledEncounters.data?.items ?? []),
  ];
  const patientNames = await resolvePatientNames([
    ...encounterItems.map((encounter) => encounter.patient_id),
    ...(appointments.data?.items ?? []).map((appointment) => appointment.patient_id),
  ]);

  return (
    <div className="page-content">
      <PageHeader
        title="Dashboard"
        description={
          isAdmin
            ? "Clinic operations overview"
            : `Your encounters and appointments, Dr. ${user.full_name.split(" ").pop()}`
        }
        actions={
          isAdmin ? (
            <>
              <Link href="/dashboard/intake" className={buttonClasses({ variant: "secondary" })}>
                Start intake
              </Link>
              <Link href="/dashboard/encounters/new" className={buttonClasses({})}>
                New encounter
              </Link>
            </>
          ) : undefined
        }
      />

      <div className="stat-row">
        <Stat label="Encounters in progress" value={activeEncounters.data?.total} />
        <Stat label="Encounters scheduled" value={scheduledEncounters.data?.total} />
        <Stat label={isAdmin ? "Appointments on record" : "Your appointments"} value={appointments.data?.total} />
        {isAdmin && <Stat label="Patients on record" value={patients?.data?.total} />}
      </div>

      <section className="section">
        <div className="section-head">
          <h2>Active encounters</h2>
          <Link href="/dashboard/encounters" className="section-meta">
            View all
          </Link>
        </div>
        {(activeEncounters.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No encounters in progress"
            body="Encounters moved to in progress will appear here."
          />
        ) : (
          <EncounterTable
            encounters={activeEncounters.data?.items ?? []}
            patientNames={patientNames}
          />
        )}
      </section>

      <section className="section">
        <div className="section-head">
          <h2>Scheduled encounters</h2>
          <Link href="/dashboard/encounters" className="section-meta">
            View all
          </Link>
        </div>
        {(scheduledEncounters.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No scheduled encounters"
            body="Newly scheduled encounters will appear here."
          />
        ) : (
          <EncounterTable
            encounters={scheduledEncounters.data?.items ?? []}
            patientNames={patientNames}
          />
        )}
      </section>

      <section className="section">
        <div className="section-head">
          <h2>Appointments</h2>
          <Link href="/dashboard/appointments" className="section-meta">
            View all
          </Link>
        </div>
        {(appointments.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            title="No appointments"
            body="Scheduled appointments will appear here."
          />
        ) : (
          <DataTable
            label="Appointments"
            columns={[
              { key: "patient", header: "Patient" },
              { key: "reason", header: "Reason" },
              { key: "start", header: "Start" },
              { key: "status", header: "Status" },
            ]}
            rows={appointments.data?.items ?? []}
            rowKey={(appointment) => appointment.id}
            renderRow={(appointment) => [
              patientNames.get(appointment.patient_id) ?? "—",
              <Link key="r" href={`/dashboard/appointments/${appointment.id}`}>
                {appointment.reason}
              </Link>,
              formatDateTime(appointment.scheduled_start),
              <StatusBadge key="s" status={appointment.status} />,
            ]}
          />
        )}
      </section>

      {isAdmin && auditEvents?.data && (
        <section className="section">
          <div className="section-head">
            <h2>Recent audit events</h2>
            <Link href="/dashboard/audit" className="section-meta">
              View all
            </Link>
          </div>
          {auditEvents.data.items.length === 0 ? (
            <EmptyState title="No audit events yet" body="System activity will be recorded here." />
          ) : (
            <DataTable
              label="Recent audit events"
              columns={[
                { key: "when", header: "When" },
                { key: "action", header: "Action" },
                { key: "entity", header: "Entity" },
                { key: "outcome", header: "Outcome" },
              ]}
              rows={auditEvents.data.items}
              rowKey={(event) => event.id}
              renderRow={(event) => [
                formatDateTime(event.created_at),
                event.action,
                <span key="e" className="mono">
                  {event.entity_type} · {event.entity_id.slice(0, 8)}
                </span>,
                <StatusBadge key="o" status={event.outcome} />,
              ]}
            />
          )}
        </section>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value ?? "—"}</div>
    </div>
  );
}

function EncounterTable({
  encounters,
  patientNames,
}: {
  encounters: Encounter[];
  patientNames: Map<string, string>;
}) {
  return (
    <DataTable
      label="Encounters"
      columns={[
        { key: "patient", header: "Patient" },
        { key: "reason", header: "Reason" },
        { key: "status", header: "Status" },
        { key: "created", header: "Created" },
      ]}
      rows={encounters}
      rowKey={(encounter) => encounter.id}
      renderRow={(encounter) => [
        patientNames.get(encounter.patient_id) ?? "—",
        <Link key="r" href={`/dashboard/encounters/${encounter.id}`}>
          {encounter.reason}
        </Link>,
        <StatusBadge key="s" status={encounter.status} />,
        formatDateTime(encounter.created_at),
      ]}
    />
  );
}
