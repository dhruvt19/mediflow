"use client";

import { Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { confirmAction, notifySuccess } from "@/lib/alerts";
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

  async function handleDelete() {
    const confirmed = await confirmAction({
      title: "Remove this file?",
      text: `“${file.original_filename}” will be permanently deleted from the patient record.`,
      confirmLabel: "Remove file",
      cancelLabel: "Keep file",
      tone: "danger",
    });
    if (!confirmed) return;
    const result = await mutate(`/api/patient-files/${file.id}`, "DELETE", {});
    if (result) {
      void notifySuccess("File removed");
      router.refresh();
    }
  }

  return (
    <div className="button-row mt-0">
      <ErrorBanner message={error} />
      <Button variant="secondary" size="sm" disabled={loading} onClick={handleDelete}>
        <Trash2 size={13} aria-hidden="true" />
        {loading ? "Removing…" : "Remove"}
      </Button>
    </div>
  );
}
