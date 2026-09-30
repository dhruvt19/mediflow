"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { PatientFile } from "@/lib/types";

/**
 * Remove a patient file attachment.
 *
 * Destructive and irreversible — the bytes go with the row — so the button
 * asks for confirmation first and only an admin ever sees it. The backend
 * enforces the role; this component only hides a control the caller could not
 * use anyway.
 */
export function PatientFileDeleteButton({ file }: { file: PatientFile }) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<PatientFile>();
  const [confirming, setConfirming] = useState(false);

  async function handleDelete() {
    const result = await mutate(`/api/patient-files/${file.id}`, "DELETE", {});
    if (result) {
      router.refresh();
    }
  }

  return (
    <div className="button-row">
      <ErrorBanner message={error} />
      {confirming ? (
        <>
          <button type="button" className="secondary" onClick={() => setConfirming(false)}>
            Keep
          </button>
          <button type="button" disabled={loading} onClick={handleDelete}>
            {loading ? "Removing..." : "Confirm removal"}
          </button>
        </>
      ) : (
        <button type="button" className="secondary" onClick={() => setConfirming(true)}>
          Remove
        </button>
      )}
    </div>
  );
}
