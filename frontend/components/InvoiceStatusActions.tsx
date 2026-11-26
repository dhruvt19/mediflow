"use client";

import { useRouter } from "next/navigation";

import { ErrorBanner } from "@/components/ErrorBanner";
import { confirmAction, notifySuccess } from "@/lib/alerts";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { Invoice } from "@/lib/types";

/**
 * The lifecycle actions an invoice exposes, shown only when they are legal
 * for its current status.
 *
 * The backend owns the state machine and rejects anything else; this mapping
 * exists purely so the UI does not offer a button that can only fail. The
 * server's decision is always the one that counts.
 */
const ACTIONS: Record<Invoice["status"], { label: string; path: string; confirm?: boolean }[]> = {
  draft: [{ label: "Issue invoice", path: "issue" }],
  issued: [{ label: "Void invoice", path: "void", confirm: true }],
  partially_paid: [],
  paid: [],
  void: [],
};

export function InvoiceStatusActions({ invoice }: { invoice: Invoice }) {
  const router = useRouter();
  const { mutate, loading, error } = useJsonMutation<Invoice>();

  async function handleAction(path: string, confirm?: boolean) {
    if (
      confirm &&
      !(await confirmAction({
        title: "Void this invoice?",
        text: "Voiding cannot be undone.",
        confirmLabel: "Void invoice",
        cancelLabel: "Keep invoice",
        tone: "danger",
      }))
    ) {
      return;
    }
    const result = await mutate(`/api/invoices/${invoice.id}/${path}`, "POST", {});
    if (result) {
      void notifySuccess(path === "void" ? "Invoice voided" : "Invoice issued");
      router.refresh();
    }
  }

  const actions = ACTIONS[invoice.status];

  return (
    <div>
      <ErrorBanner message={error} />
      {actions.length > 0 && (
        <div className="button-row">
          {actions.map((action) => (
            <button
              key={action.path}
              type="button"
              className={action.confirm ? "secondary" : undefined}
              disabled={loading}
              onClick={() => handleAction(action.path, action.confirm)}
            >
              {loading ? "Working..." : action.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
