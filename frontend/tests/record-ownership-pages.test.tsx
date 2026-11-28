/**
 * AUD-014: patient-scoped detail pages refuse a record that belongs to a
 * different patient than the one in the URL.
 *
 * The pages are async server components, so they are called directly with
 * mocked data access. `notFound()` throws in Next.js; the mock does the same
 * so a refused page is observable as a rejection.
 */

import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));

vi.mock("server-only", () => ({}));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
  redirect: (url: string) => {
    throw new Error(`NEXT_REDIRECT ${url}`);
  },
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("@/lib/session", () => ({
  getCurrentUser: async () => ({ id: "u-1", role: "admin", full_name: "Admin" }),
}));
vi.mock("@/lib/api", () => ({ apiGet }));

import InvoiceDetailPage from "@/app/dashboard/patients/[patientId]/billing/[invoiceId]/page";
import CounsellingDetailPage from "@/app/dashboard/patients/[patientId]/counselling/[sessionId]/page";
import MedicationDetailPage from "@/app/dashboard/patients/[patientId]/medications/[recordId]/page";
import { belongsToPatient } from "@/lib/record-ownership";

const URL_PATIENT = "22222222-2222-2222-2222-222222222222";
const OTHER_PATIENT = "33333333-3333-3333-3333-333333333333";
const RECORD_ID = "44444444-4444-4444-4444-444444444444";

const EMPTY_PAGE = { items: [], total: 0, limit: 100, offset: 0 };

function ok(data: unknown) {
  return { ok: true, status: 200, data, error: null };
}

function routeData(recordPatientId: string) {
  return (path: string) => {
    if (path === `/api/v1/patients/${URL_PATIENT}`) {
      return ok({ id: URL_PATIENT, first_name: "Asha", last_name: "Rao" });
    }
    if (path.endsWith("/lines") || path.endsWith("/payments")) return ok(EMPTY_PAGE);
    return ok({
      id: RECORD_ID,
      patient_id: recordPatientId,
      status: "draft",
      currency: "INR",
      total_amount: "0.00",
      amount_paid: "0.00",
      balance_due: "0.00",
      topic: "Diet",
      category: "lifestyle",
      format: "in_person",
      session_date: "2026-11-27T06:30:00Z",
      medication_name: "Metformin",
    });
  };
}

const PAGES = [
  {
    name: "invoice",
    render: () =>
      InvoiceDetailPage({ params: Promise.resolve({ patientId: URL_PATIENT, invoiceId: RECORD_ID }) }),
  },
  {
    name: "medication record",
    render: () =>
      MedicationDetailPage({ params: Promise.resolve({ patientId: URL_PATIENT, recordId: RECORD_ID }) }),
  },
  {
    name: "counselling session",
    render: () =>
      CounsellingDetailPage({
        params: Promise.resolve({ patientId: URL_PATIENT, sessionId: RECORD_ID }),
      }),
  },
];

beforeEach(() => {
  apiGet.mockReset();
});

describe("patient-scoped detail pages (AUD-014)", () => {
  it.each(PAGES)("a $name of another patient is not found", async ({ render }) => {
    apiGet.mockImplementation(async (path: string) => routeData(OTHER_PATIENT)(path));
    await expect(render()).rejects.toThrow("NEXT_NOT_FOUND");
  });

  it.each(PAGES)("a $name of the URL patient renders", async ({ render }) => {
    apiGet.mockImplementation(async (path: string) => routeData(URL_PATIENT)(path));
    await expect(render()).resolves.toBeTruthy();
  });
});

describe("belongsToPatient", () => {
  it("matches ids regardless of letter case", () => {
    expect(belongsToPatient({ patient_id: "ABCD-1" }, { id: "abcd-1" })).toBe(true);
    expect(belongsToPatient({ patient_id: "abcd-1" }, { id: "abcd-2" })).toBe(false);
  });
});
