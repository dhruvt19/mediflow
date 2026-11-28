import type { IntakeState } from "@/lib/types";

/** Reviewer-facing names for interview plan fields. */
const FIELD_LABELS: Record<string, string> = {
  symptom_onset: "Symptom onset",
  symptom_duration: "Symptom duration",
  associated_symptoms: "Other symptoms",
  current_medications: "Current medications",
  known_allergies: "Known allergies",
  patient_concerns: "Patient concerns",
};

export function intakeFieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? field.replace(/_/g, " ");
}

/**
 * The interview's recorded answers as the reviewer must see them (AUD-022):
 * each value says whether it is the patient's own words or a value the AI
 * read out of the answer, and anything the patient only *mentioned* while
 * answering another question is listed separately as unconfirmed — it was
 * never recorded as an answer.
 */
export function IntakeAnswerReview({ state }: { state: IntakeState }) {
  const provenance = state.field_provenance ?? {};
  const answered = Object.keys(provenance);
  const mentions = Object.entries(state.unconfirmed_mentions ?? {});

  if (answered.length === 0 && mentions.length === 0) return null;

  return (
    <div className="intake-answer-review">
      {answered.length > 0 && (
        <>
          <h3>Recorded answers</h3>
          <dl>
            {answered.map((field) => (
              <div key={field}>
                <dt>{intakeFieldLabel(field)}</dt>
                <dd>
                  {String(state.known_information[field] ?? "—")}{" "}
                  <span className="badge">
                    {provenance[field] === "verbatim_answer"
                      ? "Patient's own words"
                      : "Extracted by AI from the answer"}
                  </span>
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {mentions.length > 0 && (
        <>
          <h3>Mentioned but not confirmed</h3>
          <p className="field-hint">
            The patient mentioned these while answering a different question. They were not
            recorded as answers.
          </p>
          <ul>
            {mentions.map(([field, value]) => (
              <li key={field}>
                {intakeFieldLabel(field)}: {value}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
