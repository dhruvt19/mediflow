import {
  ArrowUpRight,
  BookOpen,
  CalendarClock,
  CalendarDays,
  ClipboardList,
  FileCheck,
  ScrollText,
  Stethoscope,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";

import { buttonClasses } from "@/components/ui/Button";
import { Avatar } from "@/components/ui/Avatar";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { LoadError } from "@/components/ui/LoadError";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { resolvePatientNames } from "@/lib/patient-names";
import { type CurrentUser, getCurrentUser } from "@/lib/session";
import type {
  Appointment,
  AuditEvent,
  Encounter,
  Page as ApiPage,
  Patient,
} from "@/lib/types";

const PANEL_SIZE = 6;

const HERO_DATE_FORMAT = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
});

/** "Good morning" / "Good afternoon" / "Good evening" for the given hour. */
function greetingFor(hour: number): string {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

/**
 * How the hero addresses the user: "Dr. Rao" for doctors, the first name for
 * people, and the role title for shared role accounts.
 */
function salutationFor(user: CurrentUser): string {
  const words = user.full_name
    .trim()
    .split(/\s+/)
    .filter((word) => word && !/^dr\.?$/i.test(word));
  if (words.length === 0) return user.full_name;
  if (user.role === "doctor") return `Dr. ${words[words.length - 1]}`;
  // Shared role accounts ("MediFlow Administrator") are addressed by role.
  const roleWord = words.find((word) => /^admin(istrator)?$/i.test(word));
  return roleWord ?? words[0];
}

/**
 * Operational home: the work queues the signed-in user can act on right
 * now, built only from scoped list endpoints. There is no cross-encounter
 * document-review queue endpoint in the API, so no review count is shown —
 * the hero links to the queue instead.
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

  const now = new Date();

  return (
    <div className="page-content dashboard-fill">
      <section className="hero" aria-labelledby="dashboard-title">
        <div className="hero-text">
          <p className="hero-eyebrow">
            {isAdmin ? "Clinic operations" : "Your clinical workspace"} ·{" "}
            {HERO_DATE_FORMAT.format(now)}
          </p>
          <h1 className="hero-title" id="dashboard-title">
            {greetingFor(now.getHours())}, <em>{salutationFor(user)}.</em>
          </h1>
          <p className="hero-sub">
            {isAdmin
              ? "Here is what is moving through the clinic. AI drafts are prepared for review — every clinical decision stays with the assigned doctor."
              : "Your assigned encounters and appointments. AI drafts wait for your review before anything becomes part of the record."}
          </p>
        </div>
        <div className="hero-actions">
          {isAdmin ? (
            <>
              <Link href="/dashboard/encounters/new" className={buttonClasses({ variant: "secondary" })}>
                <Stethoscope size={15} aria-hidden="true" />
                New encounter
              </Link>
              <Link href="/dashboard/intake" className={buttonClasses({})}>
                <ClipboardList size={15} aria-hidden="true" />
                Start intake
              </Link>
            </>
          ) : (
            <>
              <Link href="/dashboard/knowledge" className={buttonClasses({ variant: "secondary" })}>
                <BookOpen size={15} aria-hidden="true" />
                Knowledge search
              </Link>
              <Link href="/dashboard/documents" className={buttonClasses({})}>
                <FileCheck size={15} aria-hidden="true" />
                Open review queue
              </Link>
            </>
          )}
        </div>
      </section>

      <div className="stat-row">
        <StatTile
          href="/dashboard/encounters?status_filter=in_progress"
          icon={Stethoscope}
          tone="info"
          label="Encounters in progress"
          value={activeEncounters.data?.total}
        />
        <StatTile
          href="/dashboard/encounters?status_filter=scheduled"
          icon={CalendarClock}
          tone="brand"
          label="Encounters scheduled"
          value={scheduledEncounters.data?.total}
        />
        <StatTile
          href="/dashboard/appointments"
          icon={CalendarDays}
          tone="warning"
          label={isAdmin ? "Appointments on record" : "Your appointments"}
          value={appointments.data?.total}
        />
        {isAdmin && (
          <StatTile
            href="/dashboard/patients"
            icon={Users}
            tone="ai"
            label="Patients on record"
            value={patients?.data?.total}
          />
        )}
      </div>

      <div className="panel-grid">
        <section className="section">
          <div className="section-head">
            <h2>
              <Stethoscope size={17} aria-hidden="true" />
              Active encounters
            </h2>
            <Link href="/dashboard/encounters?status_filter=in_progress" className="section-meta">
              View all
            </Link>
          </div>
          {!activeEncounters.ok ? (
            <LoadError
              what="active encounters"
              message={activeEncounters.error?.message}
              retryHref="/dashboard"
            />
          ) : (activeEncounters.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={Stethoscope}
              title="No encounters in progress"
              body="Encounters moved to in progress will appear here."
            />
          ) : (
            <EncounterTable
              label="Active encounters"
              encounters={activeEncounters.data?.items ?? []}
              patientNames={patientNames}
            />
          )}
        </section>

        <section className="section">
          <div className="section-head">
            <h2>
              <CalendarClock size={17} aria-hidden="true" />
              Scheduled encounters
            </h2>
            <Link href="/dashboard/encounters?status_filter=scheduled" className="section-meta">
              View all
            </Link>
          </div>
          {!scheduledEncounters.ok ? (
            <LoadError
              what="scheduled encounters"
              message={scheduledEncounters.error?.message}
              retryHref="/dashboard"
            />
          ) : (scheduledEncounters.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No scheduled encounters"
              body="Newly scheduled encounters will appear here."
            />
          ) : (
            <EncounterTable
              label="Scheduled encounters"
              encounters={scheduledEncounters.data?.items ?? []}
              patientNames={patientNames}
            />
          )}
        </section>

        <section className={isAdmin ? "section" : "section section-span"}>
          <div className="section-head">
            <h2>
              <CalendarDays size={17} aria-hidden="true" />
              Appointments
            </h2>
            <Link href="/dashboard/appointments" className="section-meta">
              View all
            </Link>
          </div>
          {!appointments.ok ? (
            <LoadError
              what="appointments"
              message={appointments.error?.message}
              retryHref="/dashboard"
            />
          ) : (appointments.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={CalendarDays}
              title="No appointments"
              body="Scheduled appointments will appear here."
            />
          ) : (
            <DataTable
              label="Appointments"
              columns={[
                { key: "patient", header: "Patient" },
                { key: "reason", header: "Reason" },
                { key: "status", header: "Status" },
              ]}
              rows={appointments.data?.items ?? []}
              rowKey={(appointment) => appointment.id}
              renderRow={(appointment) => [
                <PersonCell key="p" name={patientNames.get(appointment.patient_id)} />,
                <span key="r" className="cell-stack">
                  <Link href={`/dashboard/appointments/${appointment.id}`}>
                    {appointment.reason}
                  </Link>
                  <span className="cell-sub">{formatDateTime(appointment.scheduled_start)}</span>
                </span>,
                <StatusBadge key="s" status={appointment.status} />,
              ]}
            />
          )}
        </section>

        {isAdmin && auditEvents && (
          <section className="section">
            <div className="section-head">
              <h2>
                <ScrollText size={17} aria-hidden="true" />
                Recent audit events
              </h2>
              <Link href="/dashboard/audit" className="section-meta">
                View all
              </Link>
            </div>
            {!auditEvents.ok || !auditEvents.data ? (
              <LoadError
                what="recent audit events"
                message={auditEvents.error?.message}
                retryHref="/dashboard"
              />
            ) : auditEvents.data.items.length === 0 ? (
              <EmptyState
                icon={ScrollText}
                title="No audit events yet"
                body="System activity will be recorded here."
              />
            ) : (
              <DataTable
                label="Recent audit events"
                columns={[
                  { key: "action", header: "Action" },
                  { key: "entity", header: "Entity" },
                  { key: "outcome", header: "Outcome" },
                ]}
                rows={auditEvents.data.items}
                rowKey={(event) => event.id}
                renderRow={(event) => [
                  <span key="a" className="cell-stack">
                    <span className="mono">{event.action}</span>
                    <span className="cell-sub">{formatDateTime(event.created_at)}</span>
                  </span>,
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
    </div>
  );
}

type StatTone = "brand" | "info" | "warning" | "ai";

/** A clickable operational count. Values come from real API totals only. */
function StatTile({
  href,
  icon: Icon,
  tone,
  label,
  value,
}: {
  href: string;
  icon: LucideIcon;
  tone: StatTone;
  label: string;
  value: number | undefined;
}) {
  return (
    <Link href={href} className={`stat stat-tone-${tone}`}>
      <span className="stat-icon" aria-hidden="true">
        <Icon size={19} strokeWidth={1.9} />
      </span>
      <span className="stat-text">
        <span className="stat-label">{label}</span>
        <span className="stat-value">{value ?? "—"}</span>
      </span>
      <ArrowUpRight className="stat-arrow" size={16} aria-hidden="true" />
    </Link>
  );
}

function PersonCell({ name }: { name: string | undefined }) {
  if (!name) return <span className="cell-muted">—</span>;
  return (
    <span className="person">
      <Avatar name={name} />
      <span>{name}</span>
    </span>
  );
}

function EncounterTable({
  label,
  encounters,
  patientNames,
}: {
  label: string;
  encounters: Encounter[];
  patientNames: Map<string, string>;
}) {
  return (
    <DataTable
      label={label}
      columns={[
        { key: "patient", header: "Patient" },
        { key: "reason", header: "Reason" },
        { key: "status", header: "Status" },
      ]}
      rows={encounters}
      rowKey={(encounter) => encounter.id}
      renderRow={(encounter) => [
        <PersonCell key="p" name={patientNames.get(encounter.patient_id)} />,
        <span key="r" className="cell-stack">
          <Link href={`/dashboard/encounters/${encounter.id}`}>{encounter.reason}</Link>
          <span className="cell-sub">Created {formatDateTime(encounter.created_at)}</span>
        </span>,
        <StatusBadge key="s" status={encounter.status} />,
      ]}
    />
  );
}
