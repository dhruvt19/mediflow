"use client";

import { useRouter } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Appointment, AppointmentStatus } from "@/lib/types";

const NEXT_TRANSITIONS: Record<AppointmentStatus, { label: string; status: AppointmentStatus }[]> =
  {
    scheduled: [
      { label: "Mark completed", status: "completed" },
      { label: "Cancel", status: "cancelled" },
    ],
    completed: [],
    cancelled: [],
  };

export function AppointmentStatusActions({
  appointmentId,
  status,
}: {
  appointmentId: string;
  status: AppointmentStatus;
}) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Appointment>();
  const options = NEXT_TRANSITIONS[status] ?? [];

  if (options.length === 0) return null;

  async function handleTransition(newStatus: AppointmentStatus) {
    const result = await mutate(`/api/appointments/${appointmentId}/status`, "PATCH", {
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
