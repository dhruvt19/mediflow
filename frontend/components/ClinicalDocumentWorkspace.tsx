"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ErrorBanner } from "@/components/ErrorBanner";
import { useJsonMutation } from "@/lib/use-json-mutation";
import type { ClinicalDocument } from "@/lib/types";

interface ClinicalDocumentWorkspaceProps {
  document: ClinicalDocument;
  /** True when the signed-in user is a doctor. The backend is the actual
   * authority on WHICH doctor may act on THIS document (only the
   * assigned doctor — Phase 2 spec Sections 8/10/12); this flag only
   * controls whether action controls are rendered at all. A doctor who
   * isn't assigned to this document's encounter still gets a clean 403
   * from the backend if they somehow submit one of these forms. */
  canAct: boolean;
}

/**
 * Handles the full manual clinical-document lifecycle from one page:
 * edit content while drafted, submit for review, finalize, reject (with
 * a required reason), and reopen a rejected document. Every mutation
 * sends the document's current `version` as the optimistic-concurrency
 * token (Phase 2 spec Section 11) and calls `router.refresh()` on success
 * so the page re-fetches the authoritative state from the backend rather
 * than the client guessing at it.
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

  async function handleSaveContent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = await editMutation.mutate(`/api/clinical-documents/${document.id}`, "PATCH", {
      content,
      version: document.version,
    });
    if (result) router.refresh();
  }

  async function handleSubmitForReview() {
    const result = await transitionMutation.mutate(
      `/api/clinical-documents/${document.id}/submit`,
      "POST",
      { version: document.version }
    );
    if (result) router.refresh();
  }

  async function handleFinalize() {
    const result = await transitionMutation.mutate(
      `/api/clinical-documents/${document.id}/finalize`,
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
      { version: document.version, reason: rejectionReason }
    );
    if (result) {
      setShowRejectForm(false);
      router.refresh();
    }
  }

  async function handleReopen() {
    const result = await transitionMutation.mutate(
      `/api/clinical-documents/${document.id}/reopen`,
      "POST",
      { version: document.version }
    );
    if (result) router.refresh();
  }

  return (
    <div>
      <section className="card">
        <h2>Content</h2>
        {isDrafted && canAct ? (
          <form className="form" onSubmit={handleSaveContent}>
            <textarea
              rows={12}
              required
              value={content}
              onChange={(event) => setContent(event.target.value)}
            />
            <ErrorBanner message={editMutation.error} />
            <button type="submit" disabled={editMutation.loading}>
              {editMutation.loading ? "Saving…" : "Save draft"}
            </button>
          </form>
        ) : (
          <p style={{ whiteSpace: "pre-wrap" }}>{document.content}</p>
        )}
      </section>

      {document.rejection_reason && (
        <section className="card">
          <h2>Rejection reason</h2>
          <p>{document.rejection_reason}</p>
        </section>
      )}

      {canAct && (isDrafted || isPendingReview || isRejected) && (
        <section className="card">
          <h2>Actions</h2>
          <div className="button-row">
            {isDrafted && (
              <button type="button" onClick={handleSubmitForReview} disabled={transitionMutation.loading}>
                Submit for review
              </button>
            )}
            {isPendingReview && (
              <button type="button" onClick={handleFinalize} disabled={transitionMutation.loading}>
                Finalize
              </button>
            )}
            {isPendingReview && !showRejectForm && (
              <button
                type="button"
                className="secondary"
                onClick={() => setShowRejectForm(true)}
                disabled={transitionMutation.loading}
              >
                Reject
              </button>
            )}
            {isRejected && (
              <button type="button" onClick={handleReopen} disabled={transitionMutation.loading}>
                Reopen for editing
              </button>
            )}
          </div>

          {showRejectForm && (
            <form className="form" onSubmit={handleReject}>
              <label>
                Rejection reason
                <textarea
                  required
                  rows={3}
                  value={rejectionReason}
                  onChange={(event) => setRejectionReason(event.target.value)}
                />
              </label>
              <div className="button-row">
                <button type="submit" disabled={transitionMutation.loading}>
                  Confirm rejection
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => setShowRejectForm(false)}
                  disabled={transitionMutation.loading}
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <ErrorBanner message={transitionMutation.error} />
        </section>
      )}
    </div>
  );
}
