import { Pencil } from "lucide-react";
import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ClinicalProposals } from "@/components/proposals/ClinicalProposals";
import { EncounterStatusActions } from "@/components/EncounterStatusActions";
import { ErrorBanner } from "@/components/ErrorBanner";
import { PageHeader } from "@/components/layout/PageHeader";
import { PreVisitCopilot } from "@/components/pre-visit/PreVisitCopilot";
import { Avatar } from "@/components/ui/Avatar";
import { buttonClasses } from "@/components/ui/Button";
import { DataTable } from "@/components/ui/DataTable";
import { EmptyState } from "@/components/ui/EmptyState";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { WorkflowSection } from "@/components/workflow/WorkflowSection";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getCurrentUser } from "@/lib/session";
import { resolveUserNames } from "@/lib/user-names";
import type {
  ClinicalDocument,
  ClinicalProposal,
  Encounter,
  IntakeRecord,
  Page as ApiPage,
  Patient,
  PreVisitSummary,
  ProposalDecision,
} from "@/lib/types";

export default async function EncounterDetailPage({
  params,
}: {
  params: Promise<{ encounterId: string }>;
}) {
  const user = await getCurrentUser();
  if (!user) redirect("/login");

  const { encounterId } = await params;
  const encounterResult = await apiGet<Encounter>(`/api/v1/encounters/${encounterId}`);

  if (encounterResult.status === 404) {
    notFound();
  }
  if (!encounterResult.ok || !encounterResult.data) {
    return (
      <div className="page-content">
        <ErrorBanner message={encounterResult.error?.message ?? "Failed to load encounter."} />
      </div>
    );
  }

  const encounter = encounterResult.data;
  const isActive = encounter.status === "in_progress" || encounter.status === "scheduled";
  const canDraftDocument = user.role === "doctor" && isActive;

  const [
    patientResult,
    intakeResult,
    documentsResult,
    summariesResult,
    proposalsResult,
    staffNames,
  ] = await Promise.all([
      apiGet<Patient>(`/api/v1/patients/${encounter.patient_id}`),
      apiGet<ApiPage<IntakeRecord>>(`/api/v1/encounters/${encounterId}/intake-records`, {
        limit: 50,
      }),
      apiGet<ApiPage<ClinicalDocument>>(`/api/v1/encounters/${encounterId}/clinical-documents`, {
        limit: 50,
      }),
      apiGet<ApiPage<PreVisitSummary>>(`/api/v1/pre-visit-summaries`, {
        patient_id: encounter.patient_id,
        limit: 10,
      }),
      apiGet<ApiPage<ClinicalProposal>>(`/api/v1/clinical-proposals`, {
        patient_id: encounter.patient_id,
        encounter_id: encounterId,
        limit: 20,
      }),
      resolveUserNames(user, [encounter.assigned_doctor_id], { role: "doctor" }),
    ]);
  const assignedDoctorName = staffNames.get(encounter.assigned_doctor_id);

  // An unauthorized summary list is intentionally indistinguishable from an
  // empty one at the client: the backend is the sole authorization authority
  // and its 404 must not be read as "this patient exists but is not yours".
  const summaries = summariesResult.ok && summariesResult.data ? summariesResult.data.items : [];

  const proposals =
    proposalsResult.ok && proposalsResult.data ? proposalsResult.data.items : [];

  // Decision history is fetched per proposal; the list above is a single
  // request and this is bounded by the same page size.
  const decisionEntries = await Promise.all(
    proposals.map(async (proposal) => {
      const result = await apiGet<ApiPage<ProposalDecision>>(
        `/api/v1/clinical-proposals/${proposal.id}/decisions`,
        { limit: 20 }
      );
      return [proposal.id, result.ok && result.data ? result.data.items : []] as const;
    })
  );
  const decisions = Object.fromEntries(decisionEntries) as Record<string, ProposalDecision[]>;

  const patient = patientResult.data ?? null;
  const intakeRecords = intakeResult.data?.items ?? [];
  const documents = documentsResult.data?.items ?? [];

  return (
    <div className="page-content page-split">
      <PageHeader
        title={encounter.reason}
        description={
          <>
            Encounter · created {formatDateTime(encounter.created_at)}
          </>
        }
        actions={<EncounterStatusActions encounterId={encounter.id} status={encounter.status} />}
      />

      <div className="record-head" aria-label="Encounter context">
        <div className="record-head-top">
          <div className="record-identity">
            <Avatar
              name={patient ? `${patient.first_name} ${patient.last_name}` : "?"}
              size="lg"
            />
            <div>
              <div className="record-title">
                {patient ? (
                  <Link href={`/dashboard/patients/${patient.id}`}>
                    {patient.last_name}, {patient.first_name}
                  </Link>
                ) : (
                  "Patient unavailable"
                )}
              </div>
              <div className="record-meta">
                {patient && <span>DOB {patient.date_of_birth}</span>}
                <span>
                  Status <StatusBadge status={encounter.status} />
                </span>
                <span>
                  Assigned doctor{" "}
                  {user.id === encounter.assigned_doctor_id ? (
                    "you"
                  ) : assignedDoctorName ? (
                    <span title={encounter.assigned_doctor_id}>{assignedDoctorName}</span>
                  ) : (
                    <span className="mono" title={encounter.assigned_doctor_id}>
                      {encounter.assigned_doctor_id.slice(0, 8)}
                    </span>
                  )}
                </span>
                <span className="mono" title={`Encounter ${encounter.id}`}>
                  ENC {encounter.id.slice(0, 8)}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="workspace-split">
        <div className="workspace-col">
          <WorkflowSection
            encounter={encounter}
            user={user}
            hasIntake={intakeRecords.length > 0}
          />

          <PreVisitCopilot
            patientId={encounter.patient_id}
            encounterId={encounter.id}
            patientLabel={
              patient ? `${patient.last_name}, ${patient.first_name}` : "Patient"
            }
            encounterLabel={encounter.reason}
            initialSummaries={summaries}
          />

          <ClinicalProposals
            patientId={encounter.patient_id}
            encounterId={encounter.id}
            initialProposals={proposals}
            initialDecisions={decisions}
          />
        </div>
        <div className="workspace-col">
          <section className="section">
            <div className="section-head">
              <h2>Intake records</h2>
              {/* AUD-048: one intake per visit - edit it rather than enter it again. */}
              {user.role === "admin" && isActive && intakeResult.data && (
                <Link
                  href={
                    intakeRecords.length > 0
                      ? `/dashboard/encounters/${encounterId}/intake/${intakeRecords[0].id}/edit`
                      : `/dashboard/encounters/${encounterId}/intake/new`
                  }
                  className={buttonClasses({ variant: "secondary", size: "sm" })}
                >
                  {intakeRecords.length > 0 ? "Edit intake" : "Record intake"}
                </Link>
              )}
            </div>
            <ErrorBanner message={intakeResult.error?.message ?? null} />
            {intakeResult.data && intakeRecords.length === 0 && (
              <EmptyState
                title="No intake recorded"
                body="Intake captured for this encounter will appear here."
              />
            )}
            {intakeRecords.length > 0 && (
              <DataTable
                label="Intake records"
                columns={[
                  { key: "chief", header: "Chief complaint" },
                  { key: "validation", header: "Validation" },
                  { key: "recorded", header: "Recorded" },
                  ...(user.role === "admin" && isActive ? [{ key: "actions", header: "" }] : []),
                ]}
                rows={intakeRecords}
                rowKey={(intake) => intake.id}
                renderRow={(intake) => [
                  String(intake.structured_fields.chief_complaint ?? "—"),
                  <StatusBadge key="v" status={intake.validation_status} />,
                  formatDateTime(intake.created_at),
                  ...(user.role === "admin" && isActive
                    ? [
                        <Link
                          key="e"
                          href={`/dashboard/encounters/${encounterId}/intake/${intake.id}/edit`}
                          className={buttonClasses({ variant: "secondary", size: "sm" })}
                        >
                          <Pencil size={13} aria-hidden="true" />
                          Edit
                        </Link>,
                      ]
                    : []),
                ]}
              />
            )}
          </section>

          <section className="section">
            <div className="section-head">
              <h2>Clinical documents</h2>
              {canDraftDocument && (
                <Link
                  href={`/dashboard/encounters/${encounterId}/documents/new`}
                  className={buttonClasses({ variant: "secondary", size: "sm" })}
                >
                  New document
                </Link>
              )}
            </div>
            <ErrorBanner message={documentsResult.error?.message ?? null} />
            {documentsResult.data && documents.length === 0 && (
              <EmptyState
                title="No clinical documents"
                body="Documents authored for this encounter will appear here."
              />
            )}
            {documents.length > 0 && (
              <DataTable
                label="Clinical documents"
                columns={[
                  { key: "type", header: "Type" },
                  { key: "status", header: "Status" },
                  { key: "version", header: "Version" },
                  { key: "updated", header: "Updated" },
                ]}
                rows={documents}
                rowKey={(document) => document.id}
                renderRow={(document) => [
                  <Link key="t" href={`/dashboard/documents/${document.id}`}>
                    {document.document_type.replace(/_/g, " ")}
                  </Link>,
                  <StatusBadge key="s" status={document.status} />,
                  <span key="v" className="mono">
                    v{document.version}
                  </span>,
                  formatDateTime(document.updated_at),
                ]}
              />
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
