import type { ProposalDecision } from "@/lib/types";
import { PROPOSAL_STATUS_LABEL } from "@/lib/proposals";
import { formatDateTime } from "@/lib/pre-visit";

/**
 * Immutable decision history for one proposal.
 *
 * Rendered as read-only by construction: there is no edit or delete control
 * anywhere in this feature, because the backend's decision rows are
 * append-only and cannot be changed.
 */
export function DecisionHistory({ decisions }: { decisions: ProposalDecision[] }) {
  if (decisions.length === 0) {
    return (
      <div>
        <h5>Decision history</h5>
        <p className="empty-state">No decision has been recorded yet.</p>
      </div>
    );
  }

  return (
    <details>
      <summary>Decision history ({decisions.length})</summary>
      <p className="field-hint">
        Decisions are immutable. A recorded decision is never edited or removed.
      </p>
      <ol>
        {decisions.map((decision) => (
          <li key={decision.id}>
            <strong>{PROPOSAL_STATUS_LABEL[decision.decision]}</strong>
            <span className="field-hint">
              {" "}
              · {formatDateTime(decision.decided_at)} · version {decision.proposal_version}
            </span>
            {decision.modification && (
              <div>
                <p className="field-hint">Modification recorded:</p>
                <p>{decision.modification}</p>
                <p className="field-hint">Original AI suggestion:</p>
                <p>{decision.proposal_snapshot.action}</p>
              </div>
            )}
            {decision.decision_reason && (
              <div>
                <p className="field-hint">Reason:</p>
                <p>{decision.decision_reason}</p>
              </div>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}