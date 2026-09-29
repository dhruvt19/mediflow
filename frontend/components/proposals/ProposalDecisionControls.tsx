import { DECISION_LABEL } from "@/lib/proposals";

interface ProposalDecisionControlsProps {
  disabled: boolean;
  submitting: boolean;
  /** Opens the decision dialog. Nothing is submitted from here. */
  onOpenDecision: (mode: "accepted" | "modified" | "rejected") => void;
}

/**
 * The three review actions.
 *
 * Disabled once the proposal is terminal or a submission is in flight, so a
 * triple-click cannot produce three decisions. This is UX only - the backend
 * rejects a second decision regardless. Clicking a control opens the dialog;
 * nothing is submitted until the clinician confirms there.
 */
export function ProposalDecisionControls({
  disabled,
  submitting,
  onOpenDecision,
}: ProposalDecisionControlsProps) {
  const modes = ["accepted", "modified", "rejected"] as const;

  return (
    <div className="button-row" role="group" aria-label="Review this suggestion">
      {modes.map((mode) => (
        <button
          key={mode}
          type="button"
          className={mode === "rejected" ? "secondary" : undefined}
          disabled={disabled}
          onClick={() => onOpenDecision(mode)}
        >
          {DECISION_LABEL[mode]}
        </button>
      ))}
      {submitting && (
        <span role="status" aria-live="polite">
          Saving decision…
        </span>
      )}
    </div>
  );
}