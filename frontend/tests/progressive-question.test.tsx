/**
 * AUD-030: when the next interview question cannot be loaded, the step says
 * so and offers a retry. It must not claim "There are no further questions",
 * which would let an interviewer move on believing the interview is complete.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

import { ProgressiveQuestion } from "@/components/ProgressiveQuestion";
import type { IntakeState, IntakeStateView } from "@/lib/types";

const state: IntakeState = {
  session_id: "interview",
  patient_id: "patient",
  encounter_id: null,
  flow: "returning_patient",
  known_information: {},
  missing_information: [],
  questions_asked: [],
  answers: [],
  current_question: null,
  skipped_questions: [],
  completion_status: "in_progress",
};
const view: IntakeStateView = {
  status: "questioning",
  state,
  demographics_review: null,
  history: null,
  match: null,
};

const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ProgressiveQuestion load failures", () => {
  it("shows a retryable error instead of 'no further questions'", async () => {
    const fetchMock = vi
      .fn()
      .mockImplementation(async () =>
        reply({ error_code: "internal_error", message: "The server failed." }, 500)
      );
    vi.stubGlobal("fetch", fetchMock);

    render(<ProgressiveQuestion sessionId="interview" question={null} state={state} onChanged={vi.fn()} />);

    expect(await screen.findByText(/next question could not be loaded/i)).toBeTruthy();
    expect(screen.getByText(/does not mean the interview is complete/i)).toBeTruthy();
    expect(screen.queryByText(/no further questions/i)).toBeNull();

    fetchMock.mockImplementation(async () => reply(view));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText(/no further questions right now/i)).toBeTruthy());
    expect(screen.queryByText(/could not be loaded/i)).toBeNull();
  });

  it("says there are no further questions only when the server says so", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => reply(view)));
    const onChanged = vi.fn();

    render(<ProgressiveQuestion sessionId="interview" question={null} state={state} onChanged={onChanged} />);

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(screen.getByText(/no further questions right now/i)).toBeTruthy();
  });
});

describe("ProgressiveQuestion unconfirmed mentions (AUD-022)", () => {
  it("shows an earlier mention as a hint for the field it concerns", () => {
    vi.stubGlobal("fetch", vi.fn());
    render(
      <ProgressiveQuestion
        sessionId="interview"
        question={{
          question_id: "q-5-known_allergies",
          prompt: "Do you have any known allergies?",
          targets_field: "known_allergies",
          source: "deterministic",
        }}
        state={{ ...state, unconfirmed_mentions: { known_allergies: "penicillin" } }}
        onChanged={vi.fn()}
      />
    );
    expect(screen.getByText(/Mentioned earlier \(not yet confirmed\): penicillin/)).toBeTruthy();
  });
});
