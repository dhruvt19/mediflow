/**
 * Counselling session form tests.
 *
 * The rule under test is the one the backend enforces too: a follow-up is a
 * human decision that must name what it is for. The form catches it before a
 * round trip rather than letting the server be the first to object.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { CounsellingSessionForm } from "@/components/CounsellingSessionForm";
import type { CounsellingSession } from "@/lib/types";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

const PATIENT_ID = "22222222-2222-2222-2222-222222222222";
const COUNSELLOR_ID = "55555555-5555-5555-5555-555555555555";

const CLINICIANS = [{ id: COUNSELLOR_ID, full_name: "Dr. Test Doctor" }];

function session(overrides: Partial<CounsellingSession> = {}): CounsellingSession {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    version: 1,
    patient_id: PATIENT_ID,
    encounter_id: null,
    topic: "Metformin administration",
    category: "medication",
    format: "in_person",
    session_date: "2026-09-29T10:00:00Z",
    duration_minutes: 15,
    counsellor_id: COUNSELLOR_ID,
    summary: "Explained timing and missed doses.",
    understanding: "understood",
    materials_provided: null,
    follow_up_required: false,
    follow_up_notes: null,
    recorded_by_id: COUNSELLOR_ID,
    created_at: "2026-09-29T10:00:00Z",
    updated_at: "2026-09-29T10:00:00Z",
    ...overrides,
  };
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 201,
    json: async () => session(),
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function renderForm() {
  render(
    <CounsellingSessionForm
      patientId={PATIENT_ID}
      clinicians={CLINICIANS}
      currentUserId={COUNSELLOR_ID}
    />
  );
}

function fillRequiredFields() {
  fireEvent.change(screen.getByLabelText("Topic"), {
    target: { value: "Metformin administration" },
  });
  fireEvent.change(screen.getByLabelText("What was discussed"), {
    target: { value: "Explained timing and missed doses." },
  });
}

describe("CounsellingSessionForm", () => {
  it("records what was discussed and what was observed", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.change(screen.getByLabelText("Observed understanding"), {
      target: { value: "partially_understood" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.summary).toBe("Explained timing and missed doses.");
    expect(body.understanding).toBe("partially_understood");
    expect(body.counsellor_id).toBe(COUNSELLOR_ID);
  });

  it("defaults the counsellor to the signed-in user", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.counsellor_id).toBe(COUNSELLOR_ID);
  });

  it("refuses a flagged follow-up whose notes are only whitespace", () => {
    // `required` alone would accept "   ". Trimming is the part the browser
    // cannot do, so that is the case worth pinning down here.
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByLabelText(/follow-up is needed/i));
    fireEvent.change(screen.getByLabelText("What the follow-up is for"), {
      target: { value: "   " },
    });

    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toMatch(/follow-up is for/i);
  });

  it("does not submit a flagged follow-up with empty notes", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByLabelText(/follow-up is needed/i));

    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    // Caught by the field's own `required` before the submit handler runs.
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("accepts a flagged follow-up that says what it is for", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByLabelText(/follow-up is needed/i));
    fireEvent.change(screen.getByLabelText("What the follow-up is for"), {
      target: { value: "Reinforce fluid restriction at the next visit." },
    });

    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.follow_up_required).toBe(true);
    expect(body.follow_up_notes).toBe("Reinforce fluid restriction at the next visit.");
  });

  it("sends no follow-up notes when none is flagged", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.follow_up_required).toBe(false);
    expect(body.follow_up_notes).toBeNull();
    expect(body.duration_minutes).toBeNull();
  });
});

describe("CounsellingSessionForm time zone (AUD-032)", () => {
  const originalTz = process.env.TZ;

  beforeEach(() => {
    process.env.TZ = "Asia/Kolkata";
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-11-27T06:30:00Z"));
  });

  afterEach(() => {
    vi.useRealTimers();
    process.env.TZ = originalTz;
  });

  it("pre-fills the local wall-clock time, not UTC", () => {
    renderForm();
    expect(screen.getByLabelText("When it happened")).toHaveProperty("value", "2026-11-27T12:00");
  });

  it("sends the pre-filled local time as the same instant", () => {
    renderForm();
    fillRequiredFields();
    fireEvent.click(screen.getByRole("button", { name: /Record counselling session/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.session_date).toBe("2026-11-27T06:30:00.000Z");
  });
});
