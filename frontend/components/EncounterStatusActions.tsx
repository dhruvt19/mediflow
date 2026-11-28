"use client";

import { useRouter } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { confirmAction, notifySuccess } from "@/lib/alerts";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Encounter, EncounterStatus } from "@/lib/types";

/**
 * Mirrors the backend's encounter transition table (see
 * `EncounterService._ALLOWED_TRANSITIONS`) purely for UX — only showing
 * buttons for transitions that could succeed. The backend re-validates
 * every transition server-side regardless (Phase 2 spec Section 8/11); a
 * stale/incorrect client guess here only ever results in a clean error
 * from the API, never an invalid state change.
 */
const NEXT_TRANSITIONS: Record<EncounterStatus, { label: string; status: EncounterStatus }[]> = {
  scheduled: [
    { label: "Start encounter", status: "in_progress" },
    { label: "Cancel", status: "cancelled" },
  ],
  in_progress: [
    { label: "Complete encounter", status: "completed" },
    { label: "Cancel", status: "cancelled" },
  ],
  completed: [],
  cancelled: [],
};

/** Terminal transitions ask first: neither can be undone. */
const CONFIRMATIONS: Partial<Record<EncounterStatus, Parameters<typeof confirmAction>[0]>> = {
  completed: {
    title: "Complete this encounter?",
    text: "It moves to Completed and its status can no longer change.",
    confirmLabel: "Complete encounter",
  },
  cancelled: {
    title: "Cancel this encounter?",
    text: "A cancelled encounter cannot be reopened.",
    confirmLabel: "Cancel encounter",
    cancelLabel: "Keep encounter",
    tone: "danger",
  },
};

const SUCCESS_MESSAGE: Record<EncounterStatus, string> = {
  scheduled: "Encounter scheduled",
  in_progress: "Encounter started",
  completed: "Encounter completed",
  cancelled: "Encounter cancelled",
};

export function EncounterStatusActions({
  encounterId,
  status,
}: {
  encounterId: string;
  status: EncounterStatus;
}) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Encounter>();
  const options = NEXT_TRANSITIONS[status] ?? [];

  if (options.length === 0) return null;

  async function handleTransition(newStatus: EncounterStatus) {
    const confirmation = CONFIRMATIONS[newStatus];
    if (confirmation && !(await confirmAction(confirmation))) return;
    const result = await mutate(`/api/encounters/${encounterId}/status`, "PATCH", {
      status: newStatus,
    });
    if (result) {
      void notifySuccess(SUCCESS_MESSAGE[newStatus]);
      router.refresh();
    }
  }

  return (
    <div>
      <div className="button-row mt-0">
        {options.map((option) => (
          <Button
            key={option.status}
            variant={option.status === "cancelled" ? "secondary" : "primary"}
            onClick={() => handleTransition(option.status)}
            disabled={loading}
          >
            {option.label}
          </Button>
        ))}
      </div>
      <ErrorBanner message={error} />
    </div>
  );
}
