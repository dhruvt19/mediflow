/**
 * Medication history form tests.
 *
 * Behavioural: what is submitted, and what is deliberately *not* invented.
 * The form is the point at which a partial history entry could be silently
 * completed with guessed values, so that is what these cases pin down.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import { MedicationRecordForm } from "@/components/MedicationRecordForm";
import type { MedicationRecord } from "@/lib/types";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));

const PATIENT_ID = "22222222-2222-2222-2222-222222222222";

function record(overrides: Partial<MedicationRecord> = {}): MedicationRecord {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    version: 1,
    patient_id: PATIENT_ID,
    encounter_id: null,
    name: "Metformin",
    strength: "500 mg",
    dose: "1 tablet",
    route: "oral",
    frequency: "twice daily",
    indication: "Type 2 diabetes",
    status: "active",
    start_date: "2026-01-15",
    end_date: null,
    prescribed_by_id: null,
    notes: null,
    created_by_id: "55555555-5555-5555-5555-555555555555",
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
    json: async () => record(),
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("MedicationRecordForm", () => {
  it("asks for a name only", () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} />);

    expect(screen.getByLabelText(/Medication name/)).toBeTruthy();
    expect(screen.getByLabelText(/Strength/)).toBeTruthy();
  });

  it("submits only the name when nothing else is filled in", async () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText(/Medication name/), {
      target: { value: "Amlodipine" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Add to history/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.patient_id).toBe(PATIENT_ID);
    expect(body.name).toBe("Amlodipine");
    // A partial entry stays partial. The form must not invent a dose, a route
    // or a start date just because a field is empty.
    expect(body.dose).toBeNull();
    expect(body.route).toBeNull();
    expect(body.start_date).toBeNull();
    expect(body.end_date).toBeNull();
  });

  it("posts to the collection when creating", () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} />);
    fireEvent.change(screen.getByLabelText(/Medication name/), {
      target: { value: "Amlodipine" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add to history/ }));

    expect(fetchMock.mock.calls[0][0]).toBe("/api/medication-records");
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");
  });

  it("patches the record when correcting one", () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} record={record()} />);
    fireEvent.click(screen.getByRole("button", { name: /Save changes/ }));

    expect(fetchMock.mock.calls[0][0]).toBe(`/api/medication-records/${record().id}`);
    expect(fetchMock.mock.calls[0][1].method).toBe("PATCH");
    // AUD-050: the correction names the version it was made against.
    expect(JSON.parse(fetchMock.mock.calls[0][1].body as string).version).toBe(1);
  });

  it("prefills a correction with what is already recorded", () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} record={record()} />);

    const name = screen.getByLabelText(/Medication name/) as HTMLInputElement;
    const strength = screen.getByLabelText(/Strength/) as HTMLInputElement;

    expect(name.value).toBe("Metformin");
    expect(strength.value).toBe("500 mg");
    // A correction must not carry a patient_id on the body: the record already
    // belongs to one patient and cannot be moved by editing it.
    fireEvent.click(screen.getByRole("button", { name: /Save changes/ }));
    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.patient_id).toBeUndefined();
  });

  it("sends an explicit null to clear a field, not an empty string", () => {
    render(<MedicationRecordForm patientId={PATIENT_ID} record={record()} />);
    fireEvent.change(screen.getByLabelText(/Dose/), { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: /Save changes/ }));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body as string);
    expect(body.dose).toBeNull();
  });
});
