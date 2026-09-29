import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { ClinicalProposals } from "@/components/proposals/ClinicalProposals";
import { EncounterStatusActions } from "@/components/EncounterStatusActions";
import { ErrorBanner } from "@/components/ErrorBanner";
import { PreVisitCopilot } from "@/components/pre-visit/PreVisitCopilot";
import { StatusBadge } from "@/components/StatusBadge";
import { apiGet } from "@/lib/api";
import { getCurrentUser } from "@/lib/session";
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
      <main className="page">
        <ErrorBanner message={encounterResult.error?.message ?? "Failed to load encounter."} />
      </main>
    );
  }

  const encounter = encounterResult.data;
  const isActive = encounter.status === "in_progress" || encounter.status === "scheduled";
  const canDraftDocument = user.role === "doctor" && isActive;

  const [patientResult, intakeResult, documentsResult, summariesResult, proposalsResult] =
    await Promise.all([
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
    ]);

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

  return (
    <main className="page-wide">
      <Link href="/dashboard/encounters" className="back-link">
        &larr; All encounters
      </Link>

      <div className="page-header">
        <div>
          <h1>{encounter.reason}</h1>
          <p className="muted">
            Patient:{" "}
            {patientResult.data ? (
              <Link href={`/dashboard/patients/${encounter.patient_id}`}>
                {patientResult.data.last_name}, {patientResult.data.first_name}
              </Link>
            ) : (
              "—"
            )}
          </p>
          <StatusBadge status={encounter.status} />
        </div>
        <EncounterStatusActions encounterId={encounter.id} status={encounter.status} />
      </div>

      <PreVisitCopilot
        patientId={encounter.patient_id}
        encounterId={encounter.id}
        patientLabel={
          patientResult.data
            ? `${patientResult.data.last_name}, ${patientResult.data.first_name}`
            : "Patient"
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

      <section>
        <div className="section-title">
          <h2>Intake records</h2>
          {user.role === "admin" && isActive && (
            <Link href={`/dashboard/encounters/${encounterId}/intake/new`} className="button">
              Record intake
            </Link>
          )}
        </div>
        <ErrorBanner message={intakeResult.error?.message ?? null} />
        {intakeResult.data && intakeResult.data.items.length === 0 && (
          <p className="empty-state">No intake recorded yet.</p>
        )}
        {intakeResult.data && intakeResult.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Chief complaint</th>
                <th>Validation</th>
                <th>Recorded</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {intakeResult.data.items.map((intake) => (
                <tr key={intake.id}>
                  <td>{String(intake.structured_fields.chief_complaint ?? "—")}</td>
                  <td>
                    <StatusBadge status={intake.validation_status} />
                  </td>
                  <td>{new Date(intake.created_at).toLocaleString()}</td>
                  <td>
                    {user.role === "admin" && isActive && (
                      <Link href={`/dashboard/encounters/${encounterId}/intake/${intake.id}/edit`}>
                        Edit
                      </Link>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section>
        <div className="section-title">
          <h2>Clinical documents</h2>
          {canDraftDocument && (
            <Link href={`/dashboard/encounters/${encounterId}/documents/new`} className="button">
              New document
            </Link>
          )}
        </div>
        <ErrorBanner message={documentsResult.error?.message ?? null} />
        {documentsResult.data && documentsResult.data.items.length === 0 && (
          <p className="empty-state">No clinical documents yet.</p>
        )}
        {documentsResult.data && documentsResult.data.items.length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>Type</th>
                <th>Status</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {documentsResult.data.items.map((document) => (
                <tr key={document.id}>
                  <td>
                    <Link href={`/dashboard/documents/${document.id}`}>
                      {document.document_type.replace(/_/g, " ")}
                    </Link>
                  </td>
                  <td>
                    <StatusBadge status={document.status} />
                  </td>
                  <td>{new Date(document.updated_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
