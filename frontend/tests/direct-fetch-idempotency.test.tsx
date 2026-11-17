/**
 * MF-04: submission-key lifecycle for the three mutation paths that bypass the
 * shared hooks - the clinical-proposal decision POST, workflow start, and
 * workflow resume.
 *
 * Only the network is stubbed. The simulated backend follows the same
 * reserve / commit / replay rules as IdempotencyService and models the
 * domain conflicts each endpoint enforces on its own (proposal version check,
 * one workflow per encounter, review interrupt state).
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";

import { ClinicalProposals } from "@/components/proposals/ClinicalProposals";
import { WorkflowReviewActions } from "@/components/workflow/WorkflowReviewActions";
import { WorkflowStartButton } from "@/components/workflow/WorkflowStartButton";
import { AMBIGUOUS_RESPONSE_MESSAGE, AMBIGUOUS_TRANSPORT_MESSAGE } from "@/lib/idempotent-submission";
import type { ClinicalProposal, ProposalDecision } from "@/lib/types";

const { refresh } = vi.hoisted(() => ({ refresh: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh }),
}));

type Reply = { status: number; body: unknown };
type Outcome = "deliver" | "lose-after-commit";
type Payload = Record<string, unknown>;

function toResponse(reply: Reply): Response {
  return new Response(JSON.stringify(reply.body), {
    status: reply.status,
    headers: { "Content-Type": "application/json" },
  });
}

function errorReply(status: number, errorCode: string, message: string): Reply {
  return { status, body: { error_code: errorCode, message, correlation_id: "synthetic" } };
}

/**
 * `commit` applies one request to domain state. A 4xx/5xx reply rolls back and
 * stores nothing; a success is stored under the key and replayed for the same
 * payload.
 */
function simulatedBackend(commit: (path: string, body: Payload) => Reply) {
  const store = new Map<string, { fingerprint: string; reply: Reply } | "reserved">();
  const outcomes: Outcome[] = [];
  const gates: Array<() => void> = [];
  let holdNext = false;
  const state = { effects: 0, keys: [] as string[], bodies: [] as Payload[] };

  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
    const key = (init?.headers as Record<string, string>)["Idempotency-Key"];
    const body = JSON.parse(String(init?.body)) as Payload;
    state.keys.push(key);
    state.bodies.push(body);
    const fingerprint = `${path} ${JSON.stringify(body, Object.keys(body).sort())}`;
    const outcome = outcomes.shift() ?? "deliver";

    const existing = store.get(key);
    if (existing === "reserved") {
      return toResponse(errorReply(409, "idempotency_key_replay_in_progress", "In progress."));
    }
    if (existing) {
      if (existing.fingerprint !== fingerprint) {
        return toResponse(errorReply(409, "idempotency_key_reused", "Key reused."));
      }
      if (outcome === "lose-after-commit") throw new TypeError("Failed to fetch");
      return toResponse(existing.reply);
    }

    store.set(key, "reserved");
    if (holdNext) {
      holdNext = false;
      await new Promise<void>((release) => gates.push(release));
    }
    const reply = commit(path, body);
    if (reply.status >= 400) {
      store.delete(key);
      return toResponse(reply);
    }
    state.effects += 1;
    store.set(key, { fingerprint, reply });
    if (outcome === "lose-after-commit") throw new TypeError("Failed to fetch");
    return toResponse(reply);
  });

  vi.stubGlobal("fetch", fetchMock);
  return {
    state,
    fetchMock,
    next(...queued: Outcome[]) {
      outcomes.push(...queued);
    },
    holdNextCommit() {
      holdNext = true;
    },
    releaseHeld() {
      gates.splice(0).forEach((release) => release());
    },
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  refresh.mockReset();
  localStorage.clear();
  sessionStorage.clear();
});

// --- Clinical proposal decision ------------------------------------------------

const PATIENT_ID = "22222222-2222-2222-2222-222222222222";
const ENCOUNTER_ID = "33333333-3333-3333-3333-333333333333";

function proposal(id: string, createdAt: string): ClinicalProposal {
  return {
    id,
    patient_id: PATIENT_ID,
    encounter_id: ENCOUNTER_ID,
    version: 1,
    kind: "confirm_missing_information",
    action: `Review whether the allergy history should be clarified (${id.slice(0, 4)}).`,
    rationale: "Allergy history is not established in the record.",
    grounding_verdict: "supported",
    grounding_reason: "supported",
    evidence: [],
    evidence_refs: ["gap:allergies"],
    conflicts: [],
    gaps: [],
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
    created_at: createdAt,
    updated_at: null,
  };
}

const FIRST = proposal("11111111-1111-1111-1111-111111111111", "2026-09-29T10:00:00Z");
const SECOND = proposal("77777777-7777-7777-7777-777777777777", "2026-09-29T09:00:00Z");

/** Decides each proposal version at most once, as the backend's version check does. */
function decisionBackend(proposals: ClinicalProposal[]) {
  const versions = new Map(proposals.map((item) => [item.id, item.version]));
  return simulatedBackend((path, body) => {
    const id = path.split("/")[3];
    const current = proposals.find((item) => item.id === id) as ClinicalProposal;
    const version = versions.get(id) as number;
    if (body.expected_version !== version) {
      return errorReply(
        409,
        "concurrent_modification",
        "This proposal was decided by another request. Reload and try again."
      );
    }
    versions.set(id, version + 1);
    const status = body.decision as ClinicalProposal["status"];
    const updated: ClinicalProposal = { ...current, status, version: version + 1 };
    const recorded: ProposalDecision = {
      id: `decision-${id.slice(0, 4)}-${version}`,
      proposal_id: id,
      proposal_version: version,
      decision: body.decision as ProposalDecision["decision"],
      decided_by: "55555555-5555-5555-5555-555555555555",
      decided_at: "2026-09-29T12:42:00Z",
      decision_reason: (body.decision_reason as string | null) ?? null,
      modification: (body.modification as string | null) ?? null,
      proposal_snapshot: updated,
      correlation_id: null,
    };
    return { status: 200, body: { proposal: updated, decision: recorded } };
  });
}

function renderProposals(proposals: ClinicalProposal[] = [FIRST]) {
  return render(
    <ClinicalProposals
      patientId={PATIENT_ID}
      encounterId={ENCOUNTER_ID}
      initialProposals={proposals}
      initialDecisions={{}}
    />
  );
}

function enabledButton(name: string): HTMLElement {
  const match = screen
    .getAllByRole("button", { name })
    .find((button) => !button.hasAttribute("disabled"));
  if (!match) throw new Error(`No enabled "${name}" button`);
  return match;
}

/** Open the dialog for `label` on the first undecided proposal and confirm it. */
function decide(label: "Accept" | "Reject", reason?: string) {
  fireEvent.click(enabledButton(label));
  const dialog = screen.getByRole("dialog");
  if (reason !== undefined) {
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: reason } });
  }
  fireEvent.click(within(dialog).getByRole("button", { name: label }));
}

describe("clinical proposal decision", () => {
  it("restores rejection text after an uncertain outcome so an unchanged retry replays", async () => {
    const server = decisionBackend([FIRST]);
    renderProposals();
    server.next("lose-after-commit");
    decide("Reject", "Not relevant to this visit.");
    await screen.findByText(/may have been saved/);
    fireEvent.click(enabledButton("Reject"));
    const dialog = screen.getByRole("dialog");
    expect((within(dialog).getByRole("textbox") as HTMLTextAreaElement).value)
      .toBe("Not relevant to this visit.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await screen.findByText(/Decision recorded/);
    expect(server.state.keys).toHaveLength(2);
    expect(server.state.keys[0]).toBe(server.state.keys[1]);
    expect(server.state.bodies[0]).toEqual(server.state.bodies[1]);
    expect(server.state.effects).toBe(1);
  });

  it("retries a committed decision with a lost response under the same key, with one record", async () => {
    const server = decisionBackend([FIRST]);
    renderProposals();

    server.next("lose-after-commit");
    decide("Accept");
    await screen.findByText(/may have been saved/);
    expect(screen.queryByText(/Decision recorded/)).toBeNull();
    expect(server.state.effects).toBe(1);

    decide("Accept");
    await screen.findByText(/Decision recorded/);
    expect(server.state.keys).toHaveLength(2);
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);
    expect(screen.queryByText(/changed before your decision was saved/)).toBeNull();
  });

  it("sends a changed decision under a new key and keeps the version check", async () => {
    const server = decisionBackend([FIRST]);
    renderProposals();

    server.next("lose-after-commit");
    decide("Accept");
    await screen.findByText(/may have been saved/);

    decide("Reject", "Not relevant to this visit.");
    await screen.findByText(/changed before your decision was saved/);
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.state.bodies[1]).toMatchObject({
      decision: "rejected",
      expected_version: 1,
      decision_reason: "Not relevant to this visit.",
    });
    expect(server.state.effects).toBe(1);
  });

  it("sends one request when the confirm control is activated twice in the same tick", async () => {
    const server = decisionBackend([FIRST]);
    renderProposals();
    fireEvent.click(enabledButton("Accept"));
    const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Accept" });

    server.holdNextCommit();
    act(() => {
      confirm.click();
      confirm.click();
    });
    expect(server.fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      server.releaseHeld();
    });
    await screen.findByText(/Decision recorded/);
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
  });

  it("uses a new key for the next decision after a confirmed one", async () => {
    const server = decisionBackend([FIRST, SECOND]);
    renderProposals([FIRST, SECOND]);

    decide("Accept");
    await screen.findByText(/Decision recorded/);
    decide("Accept");
    await vi.waitFor(() => expect(screen.getAllByText(/Decision recorded/)).toHaveLength(2));

    expect(server.state.keys).toHaveLength(2);
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(2);
  });
});

describe("clinical proposal decision outcome messages", () => {
  const MAY_HAVE_BEEN_SAVED = /Your decision may have been saved/;
  const NOT_SAVED = "Your decision was not saved.";

  function respondOnce(make: () => Response | Promise<Response>) {
    const keys: string[] = [];
    const fetchMock = vi.fn(async (_path: string, init?: RequestInit) => {
      keys.push((init?.headers as Record<string, string>)["Idempotency-Key"]);
      return make();
    });
    vi.stubGlobal("fetch", fetchMock);
    return keys;
  }

  const json = (status: number, errorCode: string) => () =>
    new Response(
      JSON.stringify({ error_code: errorCode, message: "Synthetic", correlation_id: "x" }),
      { status, headers: { "Content-Type": "application/json" } }
    );

  it.each([
    ["500 with an error body", json(500, "internal_error")],
    ["502 with an unreadable body", () => new Response("<html>", { status: 502 })],
    ["503", json(503, "service_unavailable")],
    ["504", json(504, "gateway_timeout")],
    ["408", json(408, "request_timeout")],
    ["429", json(429, "rate_limited")],
    ["409 replay in progress", json(409, "idempotency_key_replay_in_progress")],
    ["200 with an unreadable body", () => new Response("not json", { status: 200 })],
    [
      "a dropped connection",
      () => {
        throw new TypeError("Failed to fetch");
      },
    ],
  ])("says the decision may have been saved after %s, and the retry reuses the key", async (_, make) => {
    const keys = respondOnce(make);
    renderProposals();

    decide("Accept");
    expect(await screen.findByText(MAY_HAVE_BEEN_SAVED)).toBeDefined();
    expect(screen.queryByText(NOT_SAVED)).toBeNull();
    expect(screen.queryByText(/Decision recorded/)).toBeNull();

    decide("Accept");
    await vi.waitFor(() => expect(keys).toHaveLength(2));
    expect(keys[1]).toBe(keys[0]);
  });

  it.each([
    ["403", json(403, "permission_denied")],
    ["404", json(404, "clinical_proposal_not_found")],
    ["422", json(422, "validation_error")],
  ])("keeps the definitive message after %s, and the next attempt uses a new key", async (_, make) => {
    const keys = respondOnce(make);
    renderProposals();

    decide("Accept");
    expect(await screen.findByText(NOT_SAVED)).toBeDefined();
    expect(screen.queryByText(MAY_HAVE_BEEN_SAVED)).toBeNull();

    decide("Accept");
    await vi.waitFor(() => expect(keys).toHaveLength(2));
    expect(keys[1]).not.toBe(keys[0]);
  });

  it("keeps the stale-version message for a definitive version conflict", async () => {
    respondOnce(() =>
      new Response(
        JSON.stringify({
          error_code: "concurrent_modification",
          message: "This proposal was decided by another request. Reload and try again.",
          correlation_id: "x",
        }),
        { status: 409, headers: { "Content-Type": "application/json" } }
      )
    );
    renderProposals();

    decide("Accept");
    expect(await screen.findByText(/changed before your decision was saved/)).toBeDefined();
    expect(screen.queryByText(MAY_HAVE_BEEN_SAVED)).toBeNull();
  });
});

// --- Workflow start -------------------------------------------------------------

function workflowBackend() {
  const started = new Set<string>();
  let reviewOpen = true;
  let regenerations = 0;
  const server = simulatedBackend((path, body) => {
    if (path === "/api/workflows") {
      const encounterId = String(body.encounter_id);
      if (started.has(encounterId)) {
        return errorReply(409, "workflow_already_exists", "A workflow already exists for this encounter.");
      }
      started.add(encounterId);
      return { status: 201, body: { id: `wf-${started.size}`, encounter_id: encounterId } };
    }
    if (!reviewOpen) {
      return errorReply(409, "workflow_not_awaiting_review", "This workflow is not awaiting review.");
    }
    if (body.decision === "approve") {
      reviewOpen = false;
      return { status: 200, body: { id: "wf-1", status: "completed" } };
    }
    if (body.regenerate) {
      regenerations += 1;
      return { status: 200, body: { id: "wf-1", regeneration_attempt: regenerations } };
    }
    reviewOpen = false;
    return { status: 200, body: { id: "wf-1", status: "rejected" } };
  });
  return { ...server, regenerations: () => regenerations };
}

function startButton(): HTMLElement {
  return screen.getByRole("button", { name: /Generate AI draft|Generating draft/ });
}

async function clickStart() {
  await act(async () => {
    fireEvent.click(startButton());
  });
}

describe("workflow start", () => {
  it("retries a committed start with a lost response under the same key, starting one workflow", async () => {
    const server = workflowBackend();
    render(<WorkflowStartButton encounterId={ENCOUNTER_ID} />);

    server.next("lose-after-commit");
    await clickStart();
    expect(await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE)).toBeDefined();
    expect(refresh).not.toHaveBeenCalled();

    await clickStart();
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);
    expect(screen.queryByText(/already exists/)).toBeNull();
  });

  it("sends a start for a different encounter under a new key", async () => {
    const server = workflowBackend();
    const view = render(<WorkflowStartButton encounterId={ENCOUNTER_ID} />);

    server.next("lose-after-commit");
    await clickStart();
    await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE);

    view.rerender(<WorkflowStartButton encounterId="88888888-8888-8888-8888-888888888888" />);
    await clickStart();
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.state.bodies[1]).toEqual({ encounter_id: "88888888-8888-8888-8888-888888888888" });
    expect(server.state.effects).toBe(2);
  });

  it("sends one request when the button is activated twice in the same tick", async () => {
    const server = workflowBackend();
    render(<WorkflowStartButton encounterId={ENCOUNTER_ID} />);
    const button = startButton();

    server.holdNextCommit();
    act(() => {
      button.click();
      button.click();
    });
    expect(server.fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      server.releaseHeld();
    });
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
  });

  it("uses a new key after a confirmed start, so the backend - not a replay - answers", async () => {
    const server = workflowBackend();
    render(<WorkflowStartButton encounterId={ENCOUNTER_ID} />);

    await clickStart();
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    await clickStart();

    expect(await screen.findByText("A workflow already exists for this encounter.")).toBeDefined();
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
  });

  it("shows an uncertain outcome for an error without a readable body", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>", { status: 502 }))
    );
    render(<WorkflowStartButton encounterId={ENCOUNTER_ID} />);
    await clickStart();
    expect(await screen.findByText(AMBIGUOUS_RESPONSE_MESSAGE)).toBeDefined();
  });
});

// --- Workflow review (resume) ---------------------------------------------------

function renderReview(regenerationAttempt = 1) {
  return (
    <WorkflowReviewActions
      workflowId="wf-1"
      canDecide
      canReject
      regenerationAttempt={regenerationAttempt}
      maxRegenerationAttempts={3}
      regenerationLimitReached={false}
    />
  );
}

async function regenerateWith(reason: string) {
  if (!screen.queryByLabelText("Rejection reason")) {
    fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
  }
  fireEvent.change(screen.getByLabelText("Rejection reason"), { target: { value: reason } });
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: /Reject & regenerate|Regenerating/ }));
  });
}

describe("workflow review decision", () => {
  it("retries a committed regeneration with a lost response under the same key, regenerating once", async () => {
    const server = workflowBackend();
    render(renderReview());

    server.next("lose-after-commit");
    await regenerateWith("Missing the medication list.");
    expect(await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE)).toBeDefined();
    expect(server.regenerations()).toBe(1);

    await regenerateWith("Missing the medication list.");
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.regenerations()).toBe(1);
    expect(screen.queryByLabelText("Rejection reason")).toBeNull();
  });

  it("retries a committed approval with a lost response as a replay, not a conflict", async () => {
    const server = workflowBackend();
    render(renderReview());

    server.next("lose-after-commit");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Approve draft" }));
    });
    await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Approve draft" }));
    });
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).toBe(server.state.keys[0]);
    expect(server.state.effects).toBe(1);
    expect(screen.queryByText(/not awaiting review/)).toBeNull();
  });

  it("sends a changed rejection reason under a new key", async () => {
    const server = workflowBackend();
    render(renderReview());

    server.next("lose-after-commit");
    await regenerateWith("Missing the medication list.");
    await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE);

    await regenerateWith("Missing the allergy history.");
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.state.bodies[1]).toEqual({
      decision: "reject",
      rejection_reason: "Missing the allergy history.",
      regenerate: true,
      expected_regeneration_attempt: 1,
    });
    expect(screen.queryByText("Key reused.")).toBeNull();
  });

  it("sends one request when approve is activated twice in the same tick", async () => {
    const server = workflowBackend();
    render(renderReview());
    const approve = screen.getByRole("button", { name: "Approve draft" });

    server.holdNextCommit();
    act(() => {
      approve.click();
      approve.click();
    });
    expect(server.fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      server.releaseHeld();
    });
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.fetchMock).toHaveBeenCalledTimes(1);
    expect(server.state.effects).toBe(1);
  });

  it("uses a new key for the same reason on the next draft after a confirmed regeneration", async () => {
    const server = workflowBackend();
    const view = render(renderReview(1));

    await regenerateWith("Missing the medication list.");
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));

    view.rerender(renderReview(2));
    await regenerateWith("Missing the medication list.");
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(2));
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.regenerations()).toBe(2);
    expect(server.state.bodies.map((body) => body.expected_regeneration_attempt)).toEqual([1, 2]);
  });

  it("treats the same reason on the next draft as new even after an unconfirmed regeneration", async () => {
    const server = workflowBackend();
    const view = render(renderReview(1));

    server.next("lose-after-commit");
    await regenerateWith("Missing the medication list.");
    await screen.findByText(AMBIGUOUS_TRANSPORT_MESSAGE);

    // A refresh shows the regenerated draft; the clinician rejects it for the same reason.
    view.rerender(renderReview(2));
    await regenerateWith("Missing the medication list.");
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(server.state.keys[1]).not.toBe(server.state.keys[0]);
    expect(server.regenerations()).toBe(2);
    expect(server.state.bodies.map((body) => body.expected_regeneration_attempt)).toEqual([1, 2]);
  });

  it("shows an uncertain outcome for an error without a readable body", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>", { status: 502 }))
    );
    render(renderReview());
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Approve draft" }));
    });
    expect(await screen.findByText(AMBIGUOUS_RESPONSE_MESSAGE)).toBeDefined();
  });
});
