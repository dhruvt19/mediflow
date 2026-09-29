"use client";

import { useCallback, useRef, useState } from "react";

import { DecisionDialog, type DecisionMode } from "@/components/proposals/DecisionDialog";
import { DecisionHistory } from "@/components/proposals/DecisionHistory";
import { ProposalCard } from "@/components/proposals/ProposalCard";
import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import { sortByCreatedAt } from "@/lib/proposals";
import type {
  ClinicalProposal,
  ProposalDecision,
  ProposalDecisionResponse,
  ProposalGenerationResult,
} from "@/lib/types";

interface ClinicalProposalsProps {
  patientId: string;
  encounterId: string;
  initialProposals: ClinicalProposal[];
  initialDecisions: Record<string, ProposalDecision[]>;
}

type RequestState = "idle" | "submitting" | "error";

/**
 * Clinician review surface for AI-suggested workflow actions.
 *
 * The UI never decides anything: it collects the clinician's intent, sends it
 * to the backend, and renders whatever the backend returns. Nothing is marked
 * decided before the response arrives, and a rejected request leaves the
 * proposal exactly as it was.
 */
export function ClinicalProposals({
  patientId,
  encounterId,
  initialProposals,
  initialDecisions,
}: ClinicalProposalsProps) {
  const generate = useJsonMutation<ProposalGenerationResult>();

  const [proposals, setProposals] = useState<ClinicalProposal[]>(initialProposals);
  const [decisions, setDecisions] =
    useState<Record<string, ProposalDecision[]>>(initialDecisions);
  const [requestState, setRequestState] = useState<RequestState>("idle");
  const [dialogFor, setDialogFor] = useState<{ id: string; mode: DecisionMode } | null>(null);
  const [staleFor, setStaleFor] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  // One request per interaction: a second click while submitting is ignored
  // outright rather than queued behind an idempotency key.
  const inFlight = useRef(false);

  const handleGenerate = useCallback(async () => {
    if (inFlight.current || generate.loading) return;
    inFlight.current = true;
    setRequestState("submitting");
    const result = await generate.mutate("/api/clinical-proposals", "POST", {
      patient_id: patientId,
      encounter_id: encounterId,
    });
    inFlight.current = false;
    if (result) {
      setProposals((current) => [...result.items, ...current]);
      setRequestState("idle");
    } else {
      setRequestState("error");
    }
  }, [encounterId, generate, patientId]);

  const handleDecide = useCallback(
    async (
      proposal: ClinicalProposal,
      detail: { modification?: string; reason?: string }
    ) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setRequestState("submitting");
      setErrors((current) => ({ ...current, [proposal.id]: "" }));
      setStaleFor(null);

      // The decision POST is issued directly rather than through
      // `useJsonMutation` so the failure body is in scope when it resolves -
      // the hook stores its error in state, which this closure would read
      // stale. The idempotency key is generated exactly as the hook does.
      const idempotencyKey =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;

      let response: Response;
      try {
        response = await fetch(`/api/clinical-proposals/${proposal.id}/decision`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: JSON.stringify({
            decision: dialogFor?.mode ?? "accepted",
            expected_version: proposal.version,
            decision_reason: detail.reason ?? null,
            modification: detail.modification ?? null,
          }),
        });
      } catch {
        inFlight.current = false;
        setDialogFor(null);
        setRequestState("error");
        setErrors((current) => ({
          ...current,
          [proposal.id]: "Your decision was not saved.",
        }));
        return;
      }

      const body = (await response.json().catch(() => null)) as
        | ProposalDecisionResponse
        | { message?: string }
        | null;

      inFlight.current = false;
      setDialogFor(null);

      if (response.ok && body && "proposal" in body) {
        // Render the authoritative response - never a locally mutated copy.
        setProposals((current) =>
          current.map((item) => (item.id === body.proposal.id ? body.proposal : item))
        );
        setDecisions((current) => ({
          ...current,
          [body.decision.proposal_id]: [
            ...(current[body.decision.proposal_id] ?? []),
            body.decision,
          ],
        }));
        setRequestState("idle");
        return;
      }

      setRequestState("error");
      const message = body && "message" in body ? (body.message ?? "") : "";
      if (message.includes("decided by another request")) {
        setStaleFor(proposal.id);
        setErrors((current) => ({
          ...current,
          [proposal.id]:
            "This proposal changed before your decision was saved. Refresh to review the latest version.",
        }));
      } else {
        setErrors((current) => ({
          ...current,
          [proposal.id]: "Your decision was not saved.",
        }));
      }
    },
    [dialogFor]
  );

  return (
    <section className="card" aria-labelledby="clinical-proposals-heading">
      <h2 id="clinical-proposals-heading">AI Clinical Workflow Assistance</h2>
      <p className="field-hint">
        AI-suggested workflow and review actions, generated from this patient&apos;s recorded
        information. These are suggestions for you to review - not diagnoses, not treatment
        recommendations, and not clinical facts. You decide; the record is unchanged until the
        backend records your decision.
      </p>

      <div className="button-row">
        <button
          type="button"
          onClick={() => void handleGenerate()}
          disabled={requestState === "submitting" || generate.loading}
        >
          {requestState === "submitting" || generate.loading
            ? "Preparing workflow suggestions…"
            : "Generate workflow suggestions"}
        </button>
      </div>

      <p role="status" aria-live="polite" aria-busy={requestState === "submitting"}>
        {requestState === "submitting"
          ? "Preparing workflow suggestions from the available record…"
          : ""}
      </p>

      {requestState === "error" && (
        <ErrorBanner message={generate.error ?? "The request could not be completed."} />
      )}

      {proposals.length === 0 ? (
        <p className="empty-state">
          No workflow proposals are currently available. This does not mean there are no clinical
          issues - it means no workflow suggestion was generated from the available record.
        </p>
      ) : (
        sortByCreatedAt(proposals).map((proposal) => (
          <div key={proposal.id}>
            <ProposalCard
              proposal={proposal}
              decisions={decisions[proposal.id] ?? []}
              submitting={requestState === "submitting"}
              error={errors[proposal.id] ?? null}
              staleNotice={
                staleFor === proposal.id
                  ? "This proposal was updated before your decision was saved. Refresh the proposal to review the latest state."
                  : null
              }
              onOpenDecision={(mode) => setDialogFor({ id: proposal.id, mode })}
              onRefresh={() => void refreshProposal(proposal.id, setProposals, setErrors)}
            />
            {dialogFor?.id === proposal.id && (
              <DecisionDialog
                mode={dialogFor.mode}
                action={proposal.action}
                submitting={requestState === "submitting"}
                onCancel={() => setDialogFor(null)}
                onConfirm={(detail) => void handleDecide(proposal, detail)}
              />
            )}
          </div>
        ))
      )}

      <details>
        <summary>All recorded decisions</summary>
        <DecisionHistory
          decisions={Object.values(decisions).flat().sort((a, b) =>
            a.decided_at < b.decided_at ? 1 : -1
          )}
        />
      </details>
    </section>
  );
}

async function refreshProposal(
  proposalId: string,
  setProposals: React.Dispatch<React.SetStateAction<ClinicalProposal[]>>,
  setErrors: React.Dispatch<React.SetStateAction<Record<string, string>>>
) {
  try {
    const response = await fetch(`/api/clinical-proposals/${proposalId}`, { cache: "no-store" });
    if (!response.ok) {
      setErrors((current) => ({
        ...current,
        [proposalId]: "This proposal could not be reloaded.",
      }));
      return;
    }
    const fresh = (await response.json()) as ClinicalProposal;
    setProposals((current) => current.map((item) => (item.id === fresh.id ? fresh : item)));
  } catch {
    setErrors((current) => ({
      ...current,
      [proposalId]: "This proposal could not be reloaded.",
    }));
  }
}