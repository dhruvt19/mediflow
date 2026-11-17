/**
 * Phase 11C-6 clinician review UI tests.
 *
 * Behavioural, not snapshot: these exercise the contract - what is rendered,
 * what is submitted, and what is *not* asserted before the backend confirms.
 * Only the network is stubbed.
 */

import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";

import { ClinicalProposals } from "@/components/proposals/ClinicalProposals";
import { ProposalCard } from "@/components/proposals/ProposalCard";
import type { ClinicalProposal, ProposalDecision } from "@/lib/types";

function proposal(overrides: Partial<ClinicalProposal> = {}): ClinicalProposal {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    patient_id: "22222222-2222-2222-2222-222222222222",
    encounter_id: "33333333-3333-3333-3333-333333333333",
    version: 1,
    kind: "confirm_missing_information",
    action: "Review whether the allergy history should be clarified.",
    rationale: "Allergy history is not established in the record.",
    grounding_verdict: "supported",
    grounding_reason: "supported",
    evidence: [
      {
        source_kind: "patient_reported",
        encounter_id: "33333333-3333-3333-3333-333333333333",
        intake_id: "44444444-4444-4444-4444-444444444444",
        document_id: null,
        recorded_at: "2026-09-12T00:00:00Z",
      },
    ],
    evidence_refs: ["gap:allergies"],
    conflicts: [],
    gaps: [
      {
        field: "allergies",
        status: "not_asked",
        origin: "intake",
        detail: "",
      },
    ],
    status: "proposed",
    proposer: {
      llm_provider: "stub",
      llm_model: "stub-model",
      prompt_version: "clinical_proposal.v1",
      proposal_schema_version: "clinical_proposal.v1",
      assertion_lexicon_version: "1.1.0",
    },
    correlation_id: null,
    created_by_id: "55555555-5555-5555-5555-555555555555",
    created_at: "2026-09-29T10:00:00Z",
    updated_at: null,
    ...overrides,
  };
}

function decision(overrides: Partial<ProposalDecision> = {}): ProposalDecision {
  return {
    id: "66666666-6666-6666-6666-666666666666",
    proposal_id: "11111111-1111-1111-1111-111111111111",
    proposal_version: 1,
    decision: "accepted",
    decided_by: "55555555-5555-5555-5555-555555555555",
    decided_at: "2026-09-29T12:42:00Z",
    decision_reason: null,
    modification: null,
    proposal_snapshot: proposal(),
    correlation_id: null,
    ...overrides,
  };
}

function renderCard(proposalValue: ClinicalProposal, decisions: ProposalDecision[] = []) {
  return (
    <ProposalCard
      proposal={proposalValue}
      decisions={decisions}
      submitting={false}
      error={null}
      staleNotice={null}
      onOpenDecision={() => undefined}
      onRefresh={() => undefined}
    />
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  cleanup();
});

describe("rendering", () => {
  it("labels the suggestion as AI-generated, never as a clinical fact", () => {
    render(renderCard(proposal()));
    expect(screen.getByText("AI-suggested workflow action")).toBeDefined();
    expect(screen.queryByText("AI Recommendation")).toBeNull();
  });

  it("renders grounding with human wording and its reason", () => {
    render(renderCard(proposal()));
    expect(screen.getByText("Supported by the record")).toBeDefined();
    expect(screen.getByText("established")).toBeDefined();
  });

  it("labels a contradicted proposal accurately", () => {
    render(
      renderCard(
        proposal({ grounding_verdict: "contradicted", grounding_reason: "polarity" })
      )
    );
    expect(screen.getByText("Contradicted by the record")).toBeDefined();
    expect(screen.queryByText("Supported by the record")).toBeNull();
  });

  it("labels an unsupported proposal accurately", () => {
    render(
      renderCard(proposal({ grounding_verdict: "unsupported", grounding_reason: "S2" }))
    );
    expect(screen.getByText("Not supported by the record")).toBeDefined();
  });

  it("renders evidence with source and date, without internal reference strings", () => {
    render(renderCard(proposal()));
    fireEvent.click(screen.getByText(/Supporting evidence/));
    const source = screen.getByText(/Patient-reported/);
    expect(source.textContent).toContain("intake record");
    expect(source.textContent).toMatch(/2026/);
    expect(screen.queryByText(/gap:allergies/)).toBeNull();
  });

  it("renders an empty state when there is no evidence", () => {
    render(renderCard(proposal({ evidence: [] })));
    expect(
      screen.getByText("No supporting evidence was recorded for this suggestion.")
    ).toBeDefined();
  });

  it("renders information gaps without turning them into negatives", () => {
    render(renderCard(proposal()));
    expect(screen.getByText("Not asked")).toBeDefined();
    expect(
      screen.getByText(/not the same as the patient not\s+having it/)
    ).toBeDefined();
    expect(screen.queryByText("No allergies")).toBeNull();
  });

  it("renders conflicts neutrally", () => {
    render(
      renderCard(
        proposal({
          conflicts: [
            {
              field: "medications",
              values: ["X", "Y"],
              newer_value: "Y",
              older_value: "X",
              source_dates: ["2026-08-01T00:00:00Z", "2026-09-01T00:00:00Z"],
              provenance: [],
              reason: "value_conflict",
            },
          ],
        })
      )
    );
    expect(screen.getByText("Record conflict")).toBeDefined();
    expect(screen.getByText("X (older record)")).toBeDefined();
    expect(screen.getByText("Y (newer record)")).toBeDefined();
    expect(screen.getByText(/Nothing here is marked correct/)).toBeDefined();
  });

  it("renders provenance separately from evidence", () => {
    render(renderCard(proposal()));
    fireEvent.click(screen.getByText("Provenance"));
    expect(screen.getByText(/Provenance is not evidence/)).toBeDefined();
    expect(screen.getByText(/stub-model/)).toBeDefined();
  });

  it("renders immutable decision history", () => {
    render(renderCard(proposal({ status: "accepted" }), [decision()]));
    fireEvent.click(screen.getByText(/Decision history/));
    const history = screen.getByText(/never edited or removed/).closest("details") as HTMLElement;
    expect(within(history).getByText("Accepted")).toBeDefined();
    expect(screen.getByText(/never edited or removed/)).toBeDefined();
    expect(screen.queryByRole("button", { name: /edit|delete/i })).toBeNull();
  });
});

describe("terminal states", () => {
  it("disables decision controls once a decision is recorded", () => {
    render(renderCard(proposal({ status: "accepted" }), [decision()]));
    for (const label of ["Accept", "Modify", "Reject"]) {
      expect(screen.getByRole("button", { name: label }).hasAttribute("disabled")).toBe(true);
    }
    expect(screen.getByText(/Decision recorded/)).toBeDefined();
  });
});

describe("decision interaction", () => {
  function renderContainer() {
    return render(
      <ClinicalProposals
        patientId="22222222-2222-2222-2222-222222222222"
        encounterId="33333333-3333-3333-3333-333333333333"
        initialProposals={[proposal()]}
        initialDecisions={{}}
      />
    );
  }

  it("accepts and renders the authoritative response", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          proposal: { ...proposal(), status: "accepted", version: 2 },
          decision: decision(),
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    renderContainer();
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Accept" }));

    await screen.findByText(/Decision recorded/);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(screen.getAllByText("Accepted").length).toBeGreaterThan(0);
  });

  it("requires text before a modification can be submitted", async () => {
    renderContainer();
    fireEvent.click(screen.getByRole("button", { name: "Modify" }));

    const dialog = screen.getByRole("dialog");
    const save = within(dialog).getByRole("button", { name: "Modify" });
    expect(save.hasAttribute("disabled")).toBe(true);

    fireEvent.change(within(dialog).getByRole("textbox"), {
      target: { value: "Confirm the current medication list with the patient." },
    });
    expect(save.hasAttribute("disabled")).toBe(false);
  });

  it("rejects a modification that reads as a record-changing instruction", async () => {
    renderContainer();
    fireEvent.click(screen.getByRole("button", { name: "Modify" }));
    const dialog = screen.getByRole("dialog");

    fireEvent.change(within(dialog).getByRole("textbox"), {
      target: { value: "update patient record now" },
    });

    expect(within(dialog).getByText(/may not express a clinical or record-changing/)).toBeDefined();
    expect(within(dialog).getByRole("button", { name: "Modify" }).hasAttribute("disabled")).toBe(
      true
    );
  });

  it("requires a reason before rejection and never fabricates one", async () => {
    renderContainer();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    const dialog = screen.getByRole("dialog");
    const reject = within(dialog).getByRole("button", { name: "Reject" });
    expect(reject.hasAttribute("disabled")).toBe(true);
    expect(within(dialog).getByRole("textbox").getAttribute("required")).not.toBeNull();
  });

  it("cancelling the dialog leaves the proposal unchanged", async () => {
    renderContainer();
    fireEvent.click(screen.getByRole("button", { name: "Modify" }));
    expect(screen.getByRole("dialog")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText(/Decision recorded/)).toBeNull();
  });
});

describe("failure handling", () => {
  it("surfaces a stale-version message instead of a generic error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error_code: "concurrent_modification",
          message: "This proposal was decided by another request. Reload and try again.",
          correlation_id: "x",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <ClinicalProposals
        patientId="22222222-2222-2222-2222-222222222222"
        encounterId="33333333-3333-3333-3333-333333333333"
        initialProposals={[proposal()]}
        initialDecisions={{}}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Accept" }));

    await screen.findByText(/changed before your decision was saved/);
    expect(screen.queryByText("Something went wrong")).toBeNull();
  });

  it("does not render a proposal as decided when the request fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ error_code: "permission_denied", message: "boom", correlation_id: "x" }),
        { status: 403, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <ClinicalProposals
        patientId="22222222-2222-2222-2222-222222222222"
        encounterId="33333333-3333-3333-3333-333333333333"
        initialProposals={[proposal()]}
        initialDecisions={{}}
      />
    );
    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Accept" }));

    await screen.findByText(/was not saved/);
    expect(screen.queryByText(/Decision recorded/)).toBeNull();
  });
});

describe("empty state", () => {
  it("does not claim there are no clinical issues", () => {
    render(
      <ClinicalProposals
        patientId="22222222-2222-2222-2222-222222222222"
        encounterId="33333333-3333-3333-3333-333333333333"
        initialProposals={[]}
        initialDecisions={{}}
      />
    );
    expect(screen.getByText(/No workflow proposals are currently available/)).toBeDefined();
    expect(
      screen.getByText(/does not mean there are no clinical\s+issues/)
    ).toBeDefined();
  });
});

describe("information hygiene", () => {
  it("writes no proposal or patient content to storage or the console", async () => {
    const consoleSpy = vi.spyOn(console, "log");
    render(renderCard(proposal()));

    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(window.location.search).not.toContain("allerg");
    expect(consoleSpy).not.toHaveBeenCalled();
  });
});