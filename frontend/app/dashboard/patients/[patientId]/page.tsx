import { Pencil } from "lucide-react";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorBanner } from "@/components/ErrorBanner";
import { PatientContextHeader } from "@/components/patient/PatientContextHeader";
import { PatientSectionNav } from "@/components/PatientSectionNav";
import { buttonClasses } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import type { Encounter, Page as ApiPage, Patient } from "@/lib/types";

export default async function PatientDetailPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { patientId } = await params;
  const patientResult = await apiGet<Patient>(`/api/v1/patients/${patientId}`);

  if (patientResult.status === 404) {
    notFound();
  }

  if (!patientResult.ok || !patientResult.data) {
    return (
      <div className="page-content">
        <ErrorBanner message={patientResult.error?.message ?? "Failed to load patient."} />
      </div>
    );
  }

  const patient = patientResult.data;
  const encountersResult = await apiGet<ApiPage<Encounter>>("/api/v1/encounters", {
    patient_id: patient.id,
    limit: 50,
  });

  const encounters = encountersResult.data?.items ?? [];

  return (
    <div className="page-content page-split">
      <PageHeader
        title={
          <>
            {patient.last_name}, {patient.first_name}
          </>
        }
        description="Patient record"
        actions={
          user.role === "admin" ? (
            <>
              <Link
                href={`/dashboard/patients/${patient.id}/edit`}
                className={buttonClasses({ variant: "secondary" })}
              >
                <Pencil size={14} aria-hidden="true" />
                Edit
              </Link>
              <Link
                href={`/dashboard/encounters/new?patientId=${patient.id}`}
                className={buttonClasses({})}
              >
                New encounter
              </Link>
            </>
          ) : undefined
        }
      />

      <PatientContextHeader patient={patient} />

      <PatientSectionNav patientId={patient.id} current="overview" />

      <div className="workspace-split split-aside-first">
        <div className="workspace-col">
          <section className="section">
            <div className="section-head">
              <h2>Contact</h2>
            </div>
            <div className="section-body">
              <dl className="dl">
                <dt>Phone</dt>
                <dd>{patient.phone_number}</dd>
                <dt>Email</dt>
                <dd>{patient.email ?? "—"}</dd>
                <dt>Address</dt>
                <dd>{patient.address ?? "—"}</dd>
              </dl>
            </div>
          </section>
        </div>
        <div className="workspace-col">
          <section className="section fill">
            <div className="section-head">
              <h2>Encounters</h2>
              {encountersResult.data && (
                <span className="section-meta">{encountersResult.data.total} on record</span>
              )}
            </div>
            <ErrorBanner message={encountersResult.error?.message ?? null} />
            {encountersResult.data && encounters.length === 0 && (
              <EmptyState
                title="No encounters on record"
                body="Encounters for this patient will appear here once scheduled."
              />
            )}
            {encounters.length > 0 && (
              <DataTable
                label="Patient encounters"
                columns={[
                  { key: "reason", header: "Reason" },
                  { key: "status", header: "Status" },
                  { key: "created", header: "Created" },
                ]}
                rows={encounters}
                rowKey={(encounter) => encounter.id}
                renderRow={(encounter) => [
                  <Link key="r" href={`/dashboard/encounters/${encounter.id}`}>
                    {encounter.reason}
                  </Link>,
                  <StatusBadge key="s" status={encounter.status} />,
                  formatDateTime(encounter.created_at),
                ]}
              />
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
