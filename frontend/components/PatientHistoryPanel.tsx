import type { HistoricalFact, PatientHistory } from "@/lib/types";

interface PatientHistoryPanelProps {
  history: PatientHistory;
}

/**
 * Returning-patient history, shown with its provenance so a clinician can see
 * where each fact came from and how much weight to give it. Nothing here is
 * inferred: the panel only lists what the record already contains.
 *
 * This component renders *only* real data. The surrounding states - loading,
 * unavailable, genuinely empty - are owned by the caller, because "we could
 * not load history" must never be rendered as "the patient has no history".
 */
export function PatientHistoryPanel({ history }: PatientHistoryPanelProps) {
  return (
    <>
      <p className="muted">
        {history.demographics.first_name} {history.demographics.last_name} &middot; DOB{" "}
        {history.demographics.date_of_birth} &middot; {history.demographics.sex}
      </p>

      <FactGroup label="Allergies" facts={history.allergies} />
      <FactGroup label="Medications" facts={history.medications} />
      <FactGroup label="Investigations" facts={history.investigations} />
      <FactGroup label="Previously documented diagnoses" facts={history.documented_diagnoses} />

      {history.prior_encounters.length > 0 && (
        <table className="data-table">
          <thead>
            <tr>
              <th>Encounter</th>
              <th>Reason</th>
              <th>Notes</th>
            </tr>
          </thead>
          <tbody>
            {history.prior_encounters.map((item) => (
              <tr key={item.encounter_id}>
                <td>{new Date(item.created_at).toLocaleDateString()}</td>
                <td>{item.reason}</td>
                <td>
                  {item.documents.length > 0
                    ? item.documents.map((document) => document.content).join(" ")
                    : "No finalized note"}
                  {item.documents_truncated && (
                    <span className="field-hint"> (documents truncated)</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <p className="field-hint">
        Showing up to {history.encounter_limit} encounters
        {history.encounters_truncated ? " (truncated)" : ""}, and up to{" "}
        {history.document_limit_per_encounter} documents per encounter
        {history.created_from || history.created_to ? ", within the requested date range" : ""}.
      </p>
    </>
  );
}

function FactGroup({ label, facts }: { label: string; facts: HistoricalFact[] }) {
  return (
    <dl>
      <dt>{label}</dt>
      <dd>
        {facts.length === 0 && "None recorded"}
        {facts.map((fact) => (
          <FactRow key={`${fact.field}:${fact.encounter_id}:${fact.value}`} fact={fact} />
        ))}
      </dd>
    </dl>
  );
}

function FactRow({ fact }: { fact: HistoricalFact }) {
  return (
    <div>
      {fact.value}
      <span className="field-hint">
        {" "}
        &mdash; {fact.recorded_at ? new Date(fact.recorded_at).toLocaleDateString() : "date unknown"}
        , {fact.source_kind.replace("_", " ")}, {fact.status}
      </span>
    </div>
  );
}
