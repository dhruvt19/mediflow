/**
 * Phase 11B-8 Pre-Visit Copilot tests.
 *
 * The behaviors under test are the safety-critical ones: the epistemic
 * separation between retrieved record, model synthesis, missing information
 * and conflict; faithful rendering of degraded generation; and the absence of
 * any mutation path against an immutable summary.
 */

import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

import { PreVisitCopilot } from "@/components/pre-visit/PreVisitCopilot";
import { ClinicalContext } from "@/components/pre-visit/ClinicalContext";
import { SummaryNarrative } from "@/components/pre-visit/SummaryNarrative";
import type { PreVisitSummary } from "@/lib/types";

function summary(overrides: Partial<PreVisitSummary["payload"]> = {}): PreVisitSummary {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    patient_id: "22222222-2222-2222-2222-222222222222",
    encounter_id: null,
    version: 1,
    prompt_version: "pre_visit_summary.v1",
    assertion_lexicon_version: "1.1.0",
    correlation_id: null,
    created_by_id: "33333333-3333-3333-3333-333333333333",
    created_at: "2026-09-29T10:42:00Z",
    payload: {
      generation_status: "generated",
      narrative: "The record documents metformin use.",
      sections: [],
      claims: [
        {
          field: "medications",
          value: "metformin",
          source_id: "intake:1",
          verdict: "supported",
          verdict_reason: "supported",
          evidence_refs: ["intake:1:medications"],
          provenance: [
            {
              source_kind: "patient_reported",
              encounter_id: "44444444-4444-4444-4444-444444444444",
              intake_id: "55555555-5555-5555-5555-555555555555",
              document_id: null,
              recorded_at: "2026-09-01T00:00:00Z",
            },
          ],
          status: "current",
        },
      ],
      dropped_claims: [],
      conflicts: [],
      gaps: [],
      facts: [],
      has_history: true,
      history_bounds: {
        encounter_limit: 20,
        document_limit_per_encounter: 5,
        encounters_truncated: false,
        created_from: null,
        created_to: null,
        retrieved_at: "2026-09-29T10:42:00Z",
      },
      ...overrides,
    },
  };
}

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  cleanup();
});

describe("generation states", () => {
  it("initial state explains the feature and does not imply absence of history", () => {
    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[]}
      />
    );
    expect(screen.getByText("No summary generated yet")).toBeDefined();
    expect(screen.getByText(/does not mean the\s+patient has no history/i)).toBeDefined();
  });

  it("complete summary renders narrative and status", () => {
    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[summary()]}
      />
    );
    expect(screen.getByText("AI pre-visit summary")).toBeDefined();
    expect(screen.getByText("Complete")).toBeDefined();
    expect(screen.getByText(/Summary v1/)).toBeDefined();
  });

  it("degraded summary never presents a fabricated narrative as an AI summary", () => {
    render(<SummaryNarrative summary={summary({ generation_status: "degraded", narrative: null })} />);
    expect(screen.getByText("AI narrative unavailable")).toBeDefined();
    expect(screen.queryByText("AI pre-visit summary")).toBeNull();
  });

  it("a fully withheld narrative is reported as withheld, not as an outage", () => {
    render(
      <SummaryNarrative
        summary={summary({ narrative: null, withheld_narrative_sentences: 3 })}
      />
    );
    expect(screen.getByText("AI narrative withheld")).toBeDefined();
    expect(screen.queryByText("AI narrative unavailable")).toBeNull();
    expect(screen.queryByText("AI pre-visit summary")).toBeNull();
    expect(screen.getByText(/3 generated sentences were withheld/)).toBeDefined();
  });
});

describe("evidence and provenance", () => {
  it("renders claims with their source and source type", () => {
    render(<SummaryNarrative summary={summary()} />);
    fireEvent.click(screen.getByText("Where this came from"));
    const source = screen.getByText(/Patient-reported/);
    expect(source.textContent).toContain("intake record");
  });

  it("renders a claim with no provenance without breaking", () => {
    const bare = summary();
    bare.payload.claims[0].provenance = [];
    render(<SummaryNarrative summary={bare} />);
    expect(screen.getByText(/No source recorded/)).toBeDefined();
  });

  it("separates model synthesis from retrieved record", () => {
    render(
      <div>
        <SummaryNarrative summary={summary()} />
        <ClinicalContext summary={summary({ facts: [] })} />
      </div>
    );
    expect(screen.getByText("AI pre-visit summary")).toBeDefined();
    expect(screen.getByText("Recent history")).toBeDefined();
    expect(screen.getByText("Medications & prescriptions")).toBeDefined();
    expect(screen.getByText("Investigations")).toBeDefined();
  });
});

describe("information gaps", () => {
  it("renders every supported gap status without reinterpreting it", () => {
    render(
      <ClinicalContext
        summary={summary({
          gaps: [
            { field: "allergies", status: "not_asked", origin: "intake", detail: "" },
            { field: "medications", status: "declined", origin: "intake", detail: "" },
            { field: "labs", status: "unavailable", origin: "intake", detail: "" },
            { field: "history", status: "unknown", origin: "record", detail: "" },
          ],
        })}
      />
    );
    expect(screen.getByText(/Not asked/)).toBeDefined();
    expect(screen.getByText(/Declined/)).toBeDefined();
    expect(screen.getByText(/Unavailable/)).toBeDefined();
    expect(screen.getByText(/Unknown/)).toBeDefined();
  });
});

describe("conflicts", () => {
  it("renders divergent values with ordering and source dates", () => {
    render(
      <ClinicalContext
        summary={summary({
          conflicts: [
            {
              field: "medications",
              values: ["X", "Y"],
              newer_value: "Y",
              older_value: "X",
              source_dates: ["2026-08-01T00:00:00Z", "2026-09-01T00:00:00Z"],
              provenance: [
                {
                  source_kind: "clinician_documented",
                  encounter_id: "e1",
                  intake_id: null,
                  document_id: "d1",
                  recorded_at: "2026-08-01T00:00:00Z",
                },
              ],
              reason: "value_conflict",
            },
          ],
        })}
      />
    );
    expect(screen.getByText("X (older record)")).toBeDefined();
    expect(screen.getByText("Y (newer record)")).toBeDefined();
    expect(screen.getByText(/Nothing here is marked correct/)).toBeDefined();
  });

  it("renders an explicit empty state when there is no conflict", () => {
    render(<ClinicalContext summary={summary()} />);
    expect(screen.getByText("No conflicting information found.")).toBeDefined();
  });
});

describe("history bounds", () => {
  it("surfaces truncation when the backend flagged it", () => {
    render(
      <ClinicalContext
        summary={summary({
          history_bounds: {
            encounter_limit: 20,
            document_limit_per_encounter: 5,
            encounters_truncated: true,
            created_from: null,
            created_to: null,
            retrieved_at: "2026-09-29T10:42:00Z",
          },
        })}
      />
    );
    expect(screen.getAllByText(/context limit was reached/).length).toBeGreaterThan(0);
  });
});

describe("generation", () => {
  it("sends exactly one request for repeated clicks and shows the returned summary", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(summary({ narrative: "Persisted narrative." })), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[]}
      />
    );

    const button = screen.getByRole("button", { name: /Generate summary/i });
    fireEvent.click(button);
    fireEvent.click(button);
    fireEvent.click(button);

    await screen.findByText("Persisted narrative.");
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("failed generation shows an error and no fabricated content", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ error_code: "llm_timeout", message: "timed out", correlation_id: "x" }),
        { status: 504, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: /Generate summary/i }));

    await screen.findByText(/No summary is shown/);
    expect(screen.queryByText("AI pre-visit summary")).toBeNull();
    // AUD-030: the backend's reason is kept, and the text does not promise
    // that nothing was saved (a timed-out request may still have committed).
    expect(screen.getByRole("alert").textContent).toContain("timed out");
    expect(screen.getByText(/may still have been saved/)).toBeTruthy();
    expect(screen.queryByText(/Nothing was saved/)).toBeNull();
  });
});

describe("immutability and information hygiene", () => {
  it("exposes no mutation action against a summary", () => {
    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[summary()]}
      />
    );
    for (const label of ["Edit", "Delete", "Update", "Remove"]) {
      expect(screen.queryByRole("button", { name: new RegExp(label, "i") })).toBeNull();
    }
  });

  it("does not leak the reason a summary is unavailable", () => {
    render(
      <PreVisitCopilot
        patientId="p"
        encounterId="e"
        patientLabel="Doe, Jane"
        encounterLabel="Review"
        initialSummaries={[]}
      />
    );
    const scope = screen.getByText("No summary generated yet").parentElement as HTMLElement;
    expect(scope.textContent).not.toMatch(/unauthorized|forbidden|403|permission/i);
    expect(within(scope).getByText(/does not mean the\s+patient has no history/i)).toBeDefined();
  });
});
