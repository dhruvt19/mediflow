import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { PatientIntakeWorkflow } from "@/components/PatientIntakeWorkflow";
import type { Encounter, IntakeStateView } from "@/lib/types";

const view: IntakeStateView = {
  status: "completed",
  state: {
    session_id: "interview", patient_id: "patient", encounter_id: null,
    flow: "returning_patient", known_information: {}, missing_information: [],
    questions_asked: [], answers: [], current_question: null,
    skipped_questions: [], completion_status: "completed",
  },
  demographics_review: null, history: null, match: null,
};
const visit: Encounter = {
  id: "visit", patient_id: "patient", assigned_doctor_id: "doctor",
  reason: "Demo consultation", status: "scheduled",
  created_at: "2026-11-23T09:00:00Z", updated_at: "2026-11-23T09:00:00Z",
};
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("completed interview visit selection", () => {
  it("preselects the only active visit and submits its ID without manual entry", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({
      items: [visit, { ...visit, id: "other", patient_id: "another-patient" },
        { ...visit, id: "closed", status: "completed" }], total: 3,
    })).mockResolvedValueOnce(reply({ encounter_id: "visit", intake_record_id: "intake", replayed: false }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view} canAttachVisit />);
    const picker = await screen.findByLabelText("Patient visit") as HTMLSelectElement;
    expect(picker.value).toBe("visit");
    expect(picker.options).toHaveLength(2);
    expect(screen.queryByLabelText("Encounter ID")).toBeNull();
    expect(fetchMock.mock.calls[0][0]).toContain("patient_id=patient");
    fireEvent.click(screen.getByRole("button", { name: "Attach to visit" }));
    await screen.findByText("Interview attached to the visit.");
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ encounter_id: "visit" });
    expect(screen.getByRole("link", { name: "Open visit" }).getAttribute("href"))
      .toBe("/dashboard/encounters/visit");
  });

  it("requires a choice between multiple visits, including visits on later pages", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ items: [visit], total: 2 }))
      .mockResolvedValueOnce(reply({ items: [{ ...visit, id: "second", reason: "Follow-up" }], total: 2 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view} canAttachVisit />);
    const picker = await screen.findByLabelText("Patient visit") as HTMLSelectElement;
    expect(picker.value).toBe("");
    expect((screen.getByRole("button", { name: "Attach to visit" }) as HTMLButtonElement).disabled).toBe(true);
    expect(fetchMock.mock.calls[1][0]).toContain("offset=1");
    fireEvent.change(picker, { target: { value: "second" } });
    expect((screen.getByRole("button", { name: "Attach to visit" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("distinguishes a failed visit lookup from no visits and supports retry", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({}, 503))
      .mockResolvedValueOnce(reply({ items: [], total: 0 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view} canAttachVisit />);
    await screen.findByText("Visits could not be loaded. Please try again.");
    expect(screen.queryByText(/No open visits/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Refresh visits" }));
    await screen.findByText(/No open visits for this patient/);
    expect(screen.getByRole("link", { name: "Create visit (new tab)" }).getAttribute("href"))
      .toBe("/dashboard/encounters/new?patientId=patient");
  });

  it("does not offer the admin attachment action to other roles", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    render(<PatientIntakeWorkflow sessionId="interview" initialView={view} />);
    await waitFor(() => expect(screen.queryByRole("combobox")).toBeNull());
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
