"use client";

import { type FormEvent, useEffect, useRef, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type {
  IntakeDeclineReason,
  IntakeQuestion,
  IntakeState,
  IntakeStateView,
} from "@/lib/types";

interface ProgressiveQuestionProps {
  sessionId: string;
  question: IntakeQuestion | null;
  state: IntakeState;
  onChanged: (view: IntakeStateView) => void;
}

/**
 * One logical question at a time. The backend owns the question sequence and
 * the interview state; this component only renders the current question and
 * returns the answer. Nothing here decides what to ask next.
 *
 * Declining is an explicit, recorded decision - not a silent skip. The backend
 * keeps the question on record as skipped/unavailable and will re-offer
 * required questions, so declining can never silently turn missing
 * information into "complete".
 */
export function ProgressiveQuestion({
  sessionId,
  question,
  state,
  onChanged,
}: ProgressiveQuestionProps) {
  const answerMutation = useJsonMutation<IntakeStateView>();
  const declineMutation = useJsonMutation<IntakeStateView>();
  const nextMutation = useJsonMutation<IntakeStateView>();
  const [answerText, setAnswerText] = useState("");
  const [declineReason, setDeclineReason] = useState<IntakeDeclineReason>("skipped");
  const requestedInitialQuestion = useRef(false);

  async function requestNext() {
    const next = await nextMutation.mutate(
      `/api/patient-intake/${sessionId}/next-question`,
      "POST",
      {}
    );
    if (next) onChanged(next);
  }

  // The backend owns the question sequence. Fetch the first question as soon
  // as this step appears, so the interviewer is never left looking at an
  // empty prompt.
  useEffect(() => {
    if (question !== null || requestedInitialQuestion.current) return;
    requestedInitialQuestion.current = true;
    void requestNext();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [question]);

  async function handleAnswer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!question) return;
    const result = await answerMutation.mutate(`/api/patient-intake/${sessionId}/answers`, "POST", {
      answer: { question_id: question.question_id, answer_text: answerText.trim() },
    });
    if (result) {
      setAnswerText("");
      requestedInitialQuestion.current = true;
      const next = await nextMutation.mutate(
        `/api/patient-intake/${sessionId}/next-question`,
        "POST",
        {}
      );
      onChanged(next ?? result);
    }
  }

  async function handleDecline(reason: IntakeDeclineReason) {
    if (!question) return;
    const result = await declineMutation.mutate(`/api/patient-intake/${sessionId}/decline`, "POST", {
      decline: {
        question_id: question.question_id,
        targets_field: question.targets_field,
        reason,
      },
    });
    if (result) {
      requestedInitialQuestion.current = true;
      const next = await nextMutation.mutate(
        `/api/patient-intake/${sessionId}/next-question`,
        "POST",
        {}
      );
      onChanged(next ?? result);
    }
  }

  const answered = state.answers.length;
  const declined = state.skipped_questions.length;

  return (
    <section className="card">
      <h2>Follow-up questions</h2>
      <p className="muted">
        {answered} answered, {declined} declined so far. Questions only clarify information for the
        clinician; they do not give a diagnosis or recommend treatment.
      </p>

      {question === null && nextMutation.loading && (
        <p role="status" aria-live="polite" className="muted">
          Loading the next question…
        </p>
      )}

      {/* AUD-030: a failed request is not "no further questions". */}
      {question === null && !nextMutation.loading && nextMutation.error && (
        <div>
          <ErrorBanner message={`The next question could not be loaded: ${nextMutation.error}`} />
          <p className="muted">
            This does not mean the interview is complete. Answers already given are kept.
          </p>
          <button type="button" className="secondary" onClick={() => void requestNext()}>
            Try again
          </button>
        </div>
      )}

      {question === null && !nextMutation.loading && !nextMutation.error && (
        <div>
          <p className="empty-state">
            There are no further questions right now.{" "}
            {state.missing_information.length > 0 && (
              <>
                Still needed: {state.missing_information.join(", ")}. Answering or declining those
                questions is required before the intake can be reviewed.
              </>
            )}
          </p>
          <button type="button" className="secondary" onClick={() => void requestNext()}>
            Check for more questions
          </button>
        </div>
      )}

      {question !== null && (
        <form className="form" onSubmit={handleAnswer}>
          <p className="question-prompt">{question.prompt}</p>
          {state.unconfirmed_mentions?.[question.targets_field] && (
            // AUD-022: a mention is a prompt to confirm, never a recorded answer.
            <p className="field-hint">
              Mentioned earlier (not yet confirmed):{" "}
              {state.unconfirmed_mentions[question.targets_field]}
            </p>
          )}
          <label>
            Answer
            <textarea
              required
              rows={3}
              value={answerText}
              onChange={(event) => setAnswerText(event.target.value)}
            />
          </label>

          <ErrorBanner message={answerMutation.error ?? declineMutation.error ?? nextMutation.error} />

          <div className="button-row">
            <button
              type="submit"
              disabled={answerMutation.loading || declineMutation.loading || nextMutation.loading}
            >
              {answerMutation.loading ? "Saving..." : "Submit answer"}
            </button>
            <label>
              Not answering because
              <select
                value={declineReason}
                onChange={(event) =>
                  setDeclineReason(event.target.value as IntakeDeclineReason)
                }
              >
                <option value="skipped">the patient declined</option>
                <option value="unavailable">the information is unavailable</option>
              </select>
            </label>
            <button
              type="button"
              className="secondary"
              onClick={() => void handleDecline(declineReason)}
              disabled={answerMutation.loading || declineMutation.loading || nextMutation.loading}
            >
              Record and continue
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
