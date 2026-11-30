import {
  claimEpistemicLabel,
  describeClaimSource,
  isSupported,
  VERDICT_REASON_LABEL,
} from "@/lib/pre-visit";
import type { PreVisitSummary, SummaryClaim } from "@/lib/types";

interface SummaryNarrativeProps {
  summary: PreVisitSummary;
}

/**
 * The model-synthesized layer.
 *
 * Visually and textually distinct from `ClinicalContext`, which renders what
 * the record contains. Nothing here is presented as an independently verified
 * clinical fact: every claim carries the grounding verdict the backend
 * computed against the authorized evidence.
 */
export function SummaryNarrative({ summary }: SummaryNarrativeProps) {
  const { narrative, sections, claims, dropped_claims, generation_status } = summary.payload;
  const withheld = summary.payload.withheld_narrative_sentences ?? 0;
  const hasNarrative = narrative !== null && narrative.trim().length > 0;
  // The model wrote a narrative, but the grounding check withheld all of it:
  // a safety outcome, not an outage, so it is not labelled "unavailable".
  const allWithheld = !hasNarrative && generation_status === "generated" && withheld > 0;

  return (
    <section aria-labelledby="ai-summary-heading">
      <h3 id="ai-summary-heading">
        {hasNarrative
          ? "AI pre-visit summary"
          : allWithheld
            ? "AI narrative withheld"
            : "AI narrative unavailable"}
      </h3>

      {!hasNarrative && (
        <p className="muted">
          {generation_status === "degraded"
            ? "The AI narrative could not be generated for this summary. The retrieved patient history and evidence are shown below - review the source information directly."
            : allWithheld
              ? "None of the generated narrative could be matched exactly to the patient record, so none of it is shown. The recorded information below is complete - review it directly."
              : "No AI narrative was produced for this summary. Review the recorded information below."}
        </p>
      )}

      {hasNarrative && (
        <>
          <p className="field-hint">
            Narrative generated from grounded patient evidence. It is a synthesis, not an
            independently verified clinical fact.
          </p>
          <p>{narrative}</p>
        </>
      )}

      {withheld > 0 && (
        <p className="field-hint">
          {withheld} generated {withheld === 1 ? "sentence was" : "sentences were"} withheld because
          the patient record does not support {withheld === 1 ? "it" : "them"}.
        </p>
      )}

      {sections.length > 0 && (
        <div>
          {sections.map((section, index) => (
            <article key={`${section.name}-${index}`}>
              <h4>{section.name}</h4>
              <p>{section.text}</p>
              <p className="field-hint">
                Provenance: {PROVENANCE_LABEL[section.provenance] ?? section.provenance}
              </p>
            </article>
          ))}
        </div>
      )}

      {claims.length > 0 && (
        <div>
          <h4>Claims supported by the record</h4>
          <ul>
            {claims.map((claim, index) => (
              <li key={`supported-${index}`}>
                <ClaimRow claim={claim} />
              </li>
            ))}
          </ul>
        </div>
      )}

      {dropped_claims.length > 0 && (
        <div>
          <h4>Statements not established by the record</h4>
          <p className="field-hint">
            The model proposed these, but the evidence did not establish them. They are shown for
            transparency and must not be read as clinical facts.
          </p>
          <ul>
            {dropped_claims.map((claim, index) => (
              <li key={`dropped-${index}`}>
                <ClaimRow claim={claim} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

const PROVENANCE_LABEL: Record<string, string> = {
  patient_record: "Patient record",
  knowledge_evidence: "Reference evidence",
  synthesis: "Model synthesis",
  unavailable: "Unavailable",
  unknown: "Unknown",
  insufficient_evidence: "Insufficient evidence",
  clinician_required: "Clinician judgement required",
};

function ClaimRow({ claim }: { claim: SummaryClaim }) {
  return (
    <div>
      <p>
        <strong>{claim.value}</strong>{" "}
        <span className="badge">
          {claimEpistemicLabel(claim)}
          {isSupported(claim) ? "" : ` (${VERDICT_REASON_LABEL[claim.verdict_reason] ?? claim.verdict_reason})`}
        </span>
      </p>
      <ClaimEvidence claim={claim} />
    </div>
  );
}

/**
 * Claim-level provenance: where the statement came from, what kind of source
 * it was, and which clinical record and date it belongs to.
 */
function ClaimEvidence({ claim }: { claim: SummaryClaim }) {
  if (claim.provenance.length === 0) {
    return <p className="field-hint">No source recorded for this statement.</p>;
  }
  return (
    <details>
      <summary>Where this came from</summary>
      <ul>
        {claim.provenance.map((source, index) => (
          <li key={index} className="field-hint">
            {describeClaimSource(source)}
          </li>
        ))}
      </ul>
    </details>
  );
}
