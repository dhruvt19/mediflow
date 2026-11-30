import { useEffect, useRef, useState } from "react";

import { DECISION_LABEL, isSafeModificationText, trimOrNull } from "@/lib/proposals";

export type DecisionMode = "accepted" | "modified" | "rejected";

interface DecisionDialogProps {
  mode: DecisionMode;
  action: string;
  submitting: boolean;
  initialText?: string;
  onCancel: () => void;
  onConfirm: (detail: { modification?: string; reason?: string }) => void;
}

/**
 * The one place a clinician states a decision.
 *
 * Modify and Reject require their text before submission is possible; Accept
 * is a plain confirmation. Nothing here marks the proposal decided - the
 * parent re-renders from the backend's authoritative response.
 */
export function DecisionDialog({
  mode,
  action,
  submitting,
  initialText = "",
  onCancel,
  onConfirm,
}: DecisionDialogProps) {
  const [text, setText] = useState(initialText);
  const [touched, setTouched] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const firstFieldRef = useRef<HTMLTextAreaElement | HTMLButtonElement>(null);

  useEffect(() => {
    firstFieldRef.current?.focus();
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        onCancel();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onCancel]);

  const requiresText = mode !== "accepted";
  const safe = mode === "modified" ? isSafeModificationText(text) : true;
  const trimmed = trimOrNull(text);
  const canSubmit = !submitting && (!requiresText || (trimmed !== null && safe));

  function handleSubmit() {
    setTouched(true);
    if (!canSubmit) return;
    if (mode === "modified") onConfirm({ modification: trimmed ?? "" });
    else if (mode === "rejected") onConfirm({ reason: trimmed ?? "" });
    else onConfirm({});
  }

  return (
    <div
      ref={dialogRef}
      role="dialog"
      aria-modal="true"
      aria-labelledby="decision-dialog-title"
      className="card"
    >
      <h3 id="decision-dialog-title">{DECISION_LABEL[mode]}</h3>

      <p className="field-hint">AI-suggested workflow action:</p>
      <p>{action}</p>

      {mode === "modified" && (
        <>
          <label>
            Modified workflow action
            <textarea
              ref={firstFieldRef as React.RefObject<HTMLTextAreaElement>}
              rows={4}
              value={text}
              maxLength={1000}
              aria-describedby="modify-hint"
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          <p className="field-hint" id="modify-hint">
            This modification will be reviewed by the application before it is recorded. It is
            your wording of the proposal - not an instruction to change the record.
          </p>
          {touched && trimmed === null && (
            <p className="field-hint">A modification is required.</p>
          )}
          {trimmed !== null && !safe && (
            <p className="field-hint">
              A modification may not express a clinical or record-changing instruction.
            </p>
          )}
        </>
      )}

      {mode === "rejected" && (
        <>
          <label>
            Why are you rejecting this suggestion?
            <textarea
              ref={firstFieldRef as React.RefObject<HTMLTextAreaElement>}
              rows={3}
              value={text}
              maxLength={2000}
              required
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          {touched && trimmed === null && (
            <p className="field-hint">A reason is required.</p>
          )}
        </>
      )}

      {mode === "accepted" && (
        <p className="field-hint">
          Accepting records that you reviewed and agree with this workflow suggestion. It does
          not change any patient record.
        </p>
      )}

      <div className="button-row">
        <button
          // Only "Accept" has no field to type in. When a reason or a
          // modification is needed this button starts disabled, so focusing it
          // left keyboard users nowhere (AUD-043); the textarea gets focus.
          ref={mode === "accepted" ? (firstFieldRef as React.RefObject<HTMLButtonElement>) : undefined}
          type="button"
          onClick={handleSubmit}
          disabled={!canSubmit}
        >
          {submitting ? "Saving decision…" : DECISION_LABEL[mode]}
        </button>
        <button type="button" className="secondary" onClick={onCancel} disabled={submitting}>
          Cancel
        </button>
      </div>
    </div>
  );
}
