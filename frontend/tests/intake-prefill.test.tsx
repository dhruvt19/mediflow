/**
 * AUD-048: details typed at the identify step are offered back to the
 * demographics and symptom steps instead of being asked for again.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));

import { PatientIntakeWorkflow } from "@/components/PatientIntakeWorkflow";
import type { IntakeStateView } from "@/lib/types";

function view(status: IntakeStateView["status"]): IntakeStateView {
  return {
    status,
    state: {
      session_id: "interview",
      patient_id: status === "needs_demographics" ? null : "patient",
      encounter_id: null,
      flow: "new_patient",
      known_information: {},
      missing_information: [],
      questions_asked: [],
      answers: [],
      current_question: null,
      skipped_questions: [],
      completion_status: "in_progress",
    },
    demographics_review: null,
    history: null,
    match: null,
    prefill: {
      first_name: "Aarav",
      last_name: "Mehra",
      date_of_birth: "1972-05-10",
      phone_number: "9000012345",
      email: null,
      reason_for_visit: "Dizziness after skipping meals",
    },
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("intake pre-fill (AUD-048)", () => {
  it("starts the demographics step with the identify-step details", () => {
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view("needs_demographics")} />);

    expect(screen.getByLabelText(/First name/)).toHaveProperty("value", "Aarav");
    expect(screen.getByLabelText(/Last name/)).toHaveProperty("value", "Mehra");
    expect(screen.getByLabelText(/Date of birth/)).toHaveProperty("value", "1972-05-10");
    expect(screen.getByLabelText(/Phone number/)).toHaveProperty("value", "9000012345");
  });

  it("starts the symptom step with the reason for visit as the chief concern", () => {
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view("needs_symptoms")} />);

    expect(screen.getByLabelText(/Chief concern/)).toHaveProperty(
      "value",
      "Dizziness after skipping meals"
    );
  });
});
