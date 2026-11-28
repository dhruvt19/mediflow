"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { Button } from "@/components/ui/Button";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { confirmAction } from "@/lib/alerts";
import { useJsonMutation } from "@/lib/use-json-mutation";
import { formatDateTime } from "@/lib/format";
import type { ClinicalDocument } from "@/lib/types";

interface ClinicalDocumentWorkspaceProps {
  document: ClinicalDocument;
  /**
   * Exact backend rule: only the doctor assigned to this document's
   * encounter may edit/transition it (enforced server-side via
   * `get_scoped_encounter` on every mutation). The page computes this from
   * the encounter's `assigned_doctor_id`, so controls are never rendered
   * for users who would only receive a 404.
   */
  canAct: boolean;
}

/**
 * Document review workspace: content on the left, an explicit review rail
 * (state, metadata, rejection reason, actions) on the right.
 *
 * Every mutation sends the document's current `version` as the
 * optimistic-concurrency token and a fresh Idempotency-Key, and disables
 * synchronously on click — a double-click or retry cannot apply a
 * transition twice. On success the page re-fetches authoritative state via
 * `router.refresh()`.
 */
export function ClinicalDocumentWorkspace({ document, canAct }: ClinicalDocumentWorkspaceProps) {
  const router = useRouter();
  const [content, setContent] = useState(document.content);
  const [rejectionReason, setRejectionReason] = useState("");
  const [showRejectForm, setShowRejectForm] = useState(false);

  const editMutation = useJsonMutation<ClinicalDocument>();
  const transitionMutation = useJsonMutation<ClinicalDocument>();

  const isDrafted = document.status === "drafted";
  const isPendingReview = document.status === "pending_review";
  const isRejected = document.status === "rejected";
  const isFinalized = document.status === "finalized";

  async function handleSaveContent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await editMutation.mutate(`/api/clinical-documents/${document.id}`, "PATCH", {
      content,
      version: document.version,
    });
    if (result) router.refresh();
  }

  async function handleTransition(action: "submit" | "finalize" | "reopen") {
    if (transitionMutation.loading) return;
    // AUD-043: a finalized document becomes part of the record, so ask first.
    if (
      action === "finalize" &&
      !(await confirmAction({
        title: "Finalize this document?",
        text: "It becomes part of the patient's record and can no longer be edited.",
        confirmLabel: "Finalize document",
        cancelLabel: "Keep reviewing",
      }))
    ) {
      return;
    }
    const result = await transitionMutation.mutate(
      `/api/clinical-documents/${document.id}/${action}`,
      "POST",
      { version: document.version }
    );
    if (result) router.refresh();
  }

  async function handleReject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await transitionMutation.mutate(
      `/api/clinical-documents/${document.id}/reject`,
      "POST",
      { version: document.version, reason: rejectionReason.trim() }
    );
    if (result) {
      setShowRejectForm(false);
      setRejectionReason("");
      router.refresh();
    }
  }

  return (
    <div className="section">
      <div className="review-grid">
        <div className="review-main">
          {isDrafted && canAct ? (
            <form className="form mt-0" onSubmit={handleSaveContent}>
              <label>
                Content
                <textarea
                  rows={16}
                  required
                  value={content}
                  onChange={(event) => setContent(event.target.value)}
                />
              </label>
              <ErrorBanner message={editMutation.error} />
              <div className="button-row mt-0">
                <Button type="submit" variant="secondary" disabled={editMutation.loading}>
                  {editMutation.loading ? "Saving…" : "Save draft"}
                </Button>
              </div>
            </form>
          ) : (
            <p className="doc-content">{document.content}</p>
          )}
        </div>

        <aside className="review-rail" aria-label="Review">
          <div className="rail-group">
            <span className="rail-label">State</span>
            <div>
              <StatusBadge status={document.status} />
            </div>
            <dl className="dl">
              <dt>Version</dt>
              <dd className="mono">v{document.version}</dd>
              <dt>Created</dt>
              <dd>{formatDateTime(document.created_at)}</dd>
              <dt>Updated</dt>
              <dd>{formatDateTime(document.updated_at)}</dd>
            </dl>
          </div>

          {document.rejection_reason && (
            <div className="rail-group">
              <span className="rail-label">Rejection reason</span>
              <p className="alert alert-error">{document.rejection_reason}</p>
            </div>
          )}

          {canAct && !isFinalized && (
            <div className="rail-group">
              <span className="rail-label">Actions</span>

              {isDrafted && (
                <Button
                  onClick={() => handleTransition("submit")}
                  disabled={transitionMutation.loading}
                >
                  Submit for review
                </Button>
              )}

              {isPendingReview && !showRejectForm && (
                <>
                  <Button
                    onClick={() => handleTransition("finalize")}
                    disabled={transitionMutation.loading}
                  >
                    {transitionMutation.loading ? "Working…" : "Finalize document"}
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => setShowRejectForm(true)}
                    disabled={transitionMutation.loading}
                  >
                    Reject…
                  </Button>
                </>
              )}

              {isPendingReview && showRejectForm && (
                <form className="form mt-0" onSubmit={handleReject}>
                  <label>
                    Rejection reason
                    <textarea
                      required
                      rows={3}
                      value={rejectionReason}
                      onChange={(event) => setRejectionReason(event.target.value)}
                    />
                  </label>
                  <div className="button-row mt-0">
                    <Button type="submit" variant="danger" disabled={transitionMutation.loading}>
                      {transitionMutation.loading ? "Rejecting…" : "Confirm rejection"}
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => setShowRejectForm(false)}
                      disabled={transitionMutation.loading}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              )}

              {isRejected && (
                <Button
                  variant="secondary"
                  onClick={() => handleTransition("reopen")}
                  disabled={transitionMutation.loading}
                >
                  Reopen for editing
                </Button>
              )}

              <ErrorBanner message={transitionMutation.error} />
            </div>
          )}

          {!canAct && (
            <p className="field-hint">
              Read-only — only the assigned doctor can edit or transition this document.
            </p>
          )}

          {isFinalized && (
            <p className="field-hint">Finalized documents are terminal and cannot be edited.</p>
          )}
        </aside>
      </div>
    </div>
  );
}
