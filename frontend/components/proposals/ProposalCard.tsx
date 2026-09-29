import {
  PROPOSAL_KIND_LABEL,
  PROPOSAL_STATUS_LABEL,
  isTerminalStatus,
} from "@/lib/proposals";
import {
  claimEpistemicLabel,
  describeClaimSource,
  GAP_STATUS_LABEL,
  VERDICT_REASON_LABEL,
  formatDate,
  formatDateTime,
} from "@/lib/pre-visit";
import type { ClinicalProposal, ProposalDecision } from "@/lib/types";
import { DecisionHistory } from "@/components/proposals/DecisionHistory";
import { ProposalDecisionControls } from "@/components/proposals/ProposalDecisionControls";

interface ProposalCardProps {
  proposal: ClinicalProposal;
  decisions: ProposalDecision[];
  submitting: boolean;
  error: string | null;
  staleNotice: string | null;
  onOpenDecision: (mode: "accepted" | "modified" | "rejected") => void;
  onRefresh: () => void;
}

/**
 * One AI-suggested workflow action, with the evidence and grounding the
 * clinician needs to judge it and the controls to decide it.
 *
 * The layout is deliberately epistemic: the suggestion is labelled as
 * AI-generated, evidence is labelled as record evidence, and the clinician's
 * decision is recorded separately. Nothing here is presented as a clinical
 * fact the system established on its own.
 */
export function ProposalCard({
  proposal,
  decisions,
  submitting,
  error,
  staleNotice,
  onOpenDecision,
  onRefresh,
}: ProposalCardProps) {
  const decided = isTerminalStatus(proposal.status);

  return (
    <article className="card" aria-labelledby={`proposal-${proposal.id}-heading`}>
      <div className="page-header">
        <div>
          <h4 id={`proposal-${proposal.id}-heading`}>AI-suggested workflow action</h4>
          <p className="muted">
            {PROPOSAL_KIND_LABEL[proposal.kind]} ·{" "}
            <span className="badge">{PROPOSAL_STATUS_LABEL[proposal.status]}</span> · v
            {proposal.version}
          </p>
        </div>
      </div>

      <p>{proposal.action}</p>

      <h5>Why this was suggested</h5>
      <p className="muted">{proposal.rationale || "No rationale recorded."}</p>

      <h5>Grounding</h5>
      <p>
        <span className="badge">
          {claimEpistemicLabel({
            verdict: proposal.grounding_verdict,
            verdict_reason: proposal.grounding_reason,
          })}
        </span>{" "}
        <span className="field-hint">
          {VERDICT_REASON_LABEL[proposal.grounding_reason] ?? proposal.grounding_reason}
        </span>
      </p>

      <ProposalEvidence proposal={proposal} />
      <ProposalGaps proposal={proposal} />
      <ProposalConflicts proposal={proposal} />
      <ProposalProvenance proposal={proposal} />

      {staleNotice && (
        <p className="field-hint" role="status">
          {staleNotice}
        </p>
      )}

      {error && <p className="field-hint">{error}</p>}

      <ProposalDecisionControls
        disabled={decided || submitting}
        submitting={submitting}
        onOpenDecision={onOpenDecision}
      />

      {decided && (
        <p className="muted" role="status">
          Decision recorded. This proposal is closed and cannot be decided again.
        </p>
      )}

      <button type="button" className="secondary" onClick={onRefresh}>
        Refresh this proposal
      </button>

      <DecisionHistory decisions={decisions} />
    </article>
  );
}

function ProposalEvidence({ proposal }: { proposal: ClinicalProposal }) {
  if (proposal.evidence.length === 0) {
    return (
      <div>
        <h5>Supporting evidence</h5>
        <p className="empty-state">No supporting evidence was recorded for this suggestion.</p>
      </div>
    );
  }
  return (
    <details>
      <summary>Supporting evidence ({proposal.evidence.length})</summary>
      <ul>
        {proposal.evidence.map((source, index) => (
          <li key={index} className="field-hint">
            {describeClaimSource(source)}
          </li>
        ))}
      </ul>
    </details>
  );
}

function ProposalGaps({ proposal }: { proposal: ClinicalProposal }) {
  if (proposal.gaps.length === 0) return null;
  return (
    <div>
      <h5>Information gaps</h5>
      <p className="field-hint">
        This information is missing from the record. That is not the same as the patient not
        having it.
      </p>
      <ul>
        {proposal.gaps.map((gap, index) => (
          <li key={`${gap.field}-${index}`}>
            {gap.field} — <strong>{GAP_STATUS_LABEL[gap.status] ?? gap.status}</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ProposalConflicts({ proposal }: { proposal: ClinicalProposal }) {
  if (proposal.conflicts.length === 0) return null;
  return (
    <div>
      <h5>Record conflict</h5>
      <p className="field-hint">
        Different values are documented for the same item. Nothing here is marked correct —
        reconciliation is yours.
      </p>
      <ul>
        {proposal.conflicts.map((conflict, index) => (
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
    </div>
  );
}

function ProposalProvenance({ proposal }: { proposal: ClinicalProposal }) {
  return (
    <details>
      <summary>Provenance</summary>
      <p className="field-hint">
        AI-generated. Provenance is not evidence — it records how this suggestion was produced.
      </p>
      <ul>
        <li className="field-hint">Model: {proposal.proposer.llm_model ?? "not recorded"}</li>
        <li className="field-hint">
          Prompt version: {proposal.proposer.prompt_version ?? "not recorded"}
        </li>
        <li className="field-hint">
          Grounding contract: {proposal.proposer.assertion_lexicon_version ?? "not recorded"}
        </li>
        <li className="field-hint">Generated: {formatDateTime(proposal.created_at)}</li>
        <li className="field-hint">
          Last updated: {proposal.updated_at ? formatDate(proposal.updated_at) : "—"}
        </li>
      </ul>
    </details>
  );
}