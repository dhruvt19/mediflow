"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Workflow } from "@/lib/types";

/**
 * Repairs a workflow whose checkpoint is ahead of its database rows (BE-17).
 *
 * Reading a workflow never writes any more. When the server reports
 * `needs_reconciliation` (e.g. an approved draft whose document was never
 * created because a request failed half-way) this asks for the repair once,
 * explicitly, then re-renders the page with the restored records.
 */
export function WorkflowReconciler({ workflowId }: { workflowId: string }) {
  const router = useRouter();
  const { mutate, error } = useJsonMutation<Workflow>();
  const started = useRef(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void (async () => {
      const result = await mutate(`/api/workflows/${workflowId}/reconcile`, "POST", {});
      if (result) {
        setDone(true);
        router.refresh();
      }
    })();
  }, [mutate, router, workflowId]);

  if (error) return <ErrorBanner message={`The workflow could not be restored: ${error}`} />;
  return (
    <p role="status" aria-live="polite" className="muted">
      {done ? "Workflow records restored." : "Restoring this workflow's records…"}
    </p>
  );
}
