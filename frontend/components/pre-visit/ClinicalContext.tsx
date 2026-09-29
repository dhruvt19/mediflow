import {
  describeClaimSource,
  describeBounds,
  formatDate,
  GAP_STATUS_LABEL,
} from "@/lib/pre-visit";
import type { HistoricalFact, PreVisitSummary } from "@/lib/types";

interface ClinicalContextProps {
  summary: PreVisitSummary;
}

/**
 * What the patient's **record** contains - retrieved history, medications and
 * investigations - plus what is missing and what conflicts.
 *
 * Rendered separately from `SummaryNarrative` so the doctor can always tell
 * retrieved evidence from model synthesis. Nothing here is inferred: every
 * value is a documented fact with its source and date.
 */
export function ClinicalContext({ summary }: ClinicalContextProps) {
  const { facts, gaps, conflicts, history_bounds, has_history } = summary.payload;

  const medications = facts.filter((fact) => fact.field.includes("medication"));
  const investigations = facts.filter(
    (fact) => fact.field.includes("lab") || fact.field.includes("investigation")
  );
  const allergies = facts.filter((fact) => fact.field.includes("allerg"));
  const other = facts.filter(
    (fact) => !medications.includes(fact) && !investigations.includes(fact) && !allergies.includes(fact)
  );

  return (
    <div className="stack">
      <section aria-labelledby="history-bounds-heading">
        <h3 id="history-bounds-heading">Scope of this review</h3>
        <p className="muted">{describeBounds(history_bounds)}</p>
        {history_bounds.encounters_truncated && (
          <p className="field-hint">
            Some evidence was omitted because the context limit was reached. This is not the
            patient&apos;s complete medical history.
          </p>
        )}
        {!has_history && (
          <p className="empty-state">
            No previous encounters are on record. This means no history was found - it does not
            mean nothing happened.
          </p>
        )}
      </section>

      <div className="card-grid">
        <section aria-labelledby="recent-history-heading">
          <h3 id="recent-history-heading">Recent history</h3>
          <FactList facts={other} empty="No documented historical facts." />
        </section>

        <section aria-labelledby="medications-heading">
          <h3 id="medications-heading">Medications &amp; prescriptions</h3>
          <FactList facts={medications} empty="No medications documented." />
        </section>

        <section aria-labelledby="investigations-heading">
          <h3 id="investigations-heading">Investigations</h3>
          <FactList facts={investigations} empty="No investigations documented." />
        </section>

        <section aria-labelledby="allergies-heading">
          <h3 id="allergies-heading">Allergies</h3>
          <FactList facts={allergies} empty="No allergies documented." />
        </section>

        <section aria-labelledby="gaps-heading">
          <h3 id="gaps-heading">Information gaps</h3>
          <p className="field-hint">This information is missing. That is not the same as absent.</p>
          {gaps.length === 0 ? (
            <p className="empty-state">No gaps identified.</p>
          ) : (
            <ul>
              {gaps.map((gap, index) => (
                <li key={`${gap.field}-${index}`}>
                  {gap.field} — <strong>{GAP_STATUS_LABEL[gap.status] ?? gap.status}</strong>
                  <span className="field-hint">
                    {" "}
                    ({gap.origin === "intake" ? "intake" : "record"})
                    {gap.detail ? ` · ${gap.detail}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section aria-labelledby="conflicts-heading">
        <h3 id="conflicts-heading">Conflicting information</h3>
        {conflicts.length === 0 ? (
          <p className="empty-state">No conflicting information found.</p>
        ) : (
          <>
            <p className="field-hint">
              Different values are documented for the same item. Nothing here is marked correct -
              review the sources and dates yourself.
            </p>
            <ul>
              {conflicts.map((conflict, index) => (
                <li key={`${conflict.field}-${index}`}>
                  <strong>{conflict.field}</strong>
                  <ul>
                    {conflict.values.map((value) => (
                      <li key={value}>
                        {value}
                        {conflict.older_value === value && conflict.newer_value !== value
                          ? " (older record)"
                          : ""}
                        {conflict.newer_value === value && conflict.older_value !== value
                          ? " (newer record)"
                          : ""}
                      </li>
                    ))}
                  </ul>
                  <p className="field-hint">Sources:</p>
                  <ul>
                    {conflict.provenance.map((source, sourceIndex) => (
                      <li key={sourceIndex} className="field-hint">
                        {describeClaimSource(source)}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

function FactList({ facts, empty }: { facts: HistoricalFact[]; empty: string }) {
  if (facts.length === 0) {
    return <p className="empty-state">{empty}</p>;
  }
  return (
    <ul>
      {facts.map((fact, index) => (
        <li key={`${fact.field}-${fact.encounter_id}-${index}`}>
          <strong>{fact.value}</strong>
          <span className="field-hint">
            {" "}
            — {fact.recorded_at ? formatDate(fact.recorded_at) : "date unknown"},{" "}
            {fact.source_kind.replace("_", " ")}, {fact.status}
          </span>
        </li>
      ))}
    </ul>
  );
}
