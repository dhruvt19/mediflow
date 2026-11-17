"use client";

import { useRouter } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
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
    const result = await mutate(`/api/encounters/${encounterId}/status`, "PATCH", {
      status: newStatus,
    });
    if (result) router.refresh();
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
