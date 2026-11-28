/**
 * AUD-022: the intake review labels where each answer came from and keeps
 * incidental mentions apart from recorded answers.
 */

import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

import { IntakeAnswerReview } from "@/components/intake/IntakeAnswerReview";
import type { IntakeState } from "@/lib/types";

const base: IntakeState = {
  session_id: "interview",
  patient_id: "patient",
  encounter_id: null,
  flow: "returning_patient",
  known_information: { symptom_onset: "three days ago", known_allergies: "Penicillin, I think" },
  missing_information: [],
  questions_asked: [],
  answers: [],
  current_question: null,
  skipped_questions: [],
  completion_status: "ready_for_review",
};

afterEach(() => cleanup());

describe("IntakeAnswerReview", () => {
  it("labels verbatim answers and AI-extracted ones differently", () => {
    render(
      <IntakeAnswerReview
        state={{
          ...base,
          field_provenance: {
            symptom_onset: "model_extracted",
            known_allergies: "verbatim_answer",
          },
        }}
      />
    );
    expect(screen.getByText("Known allergies")).toBeTruthy();
    expect(screen.getByText("Patient's own words")).toBeTruthy();
    expect(screen.getByText("Extracted by AI from the answer")).toBeTruthy();
  });

  it("lists mentions separately as not recorded", () => {
    render(
      <IntakeAnswerReview
        state={{
          ...base,
          field_provenance: { symptom_onset: "model_extracted" },
          unconfirmed_mentions: { current_medications: "metformin" },
        }}
      />
    );
    expect(screen.getByText("Mentioned but not confirmed")).toBeTruthy();
    expect(screen.getByText(/Current medications: metformin/)).toBeTruthy();
  });

  it("renders nothing for an interview recorded before provenance existed", () => {
    const { container } = render(<IntakeAnswerReview state={base} />);
    expect(container.textContent).toBe("");
  });
});
