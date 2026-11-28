import Link from "next/link";

import { StatusBadge } from "@/components/ui/StatusBadge";
import { EmptyState } from "@/components/ui/EmptyState";
import { WorkflowActionPanel } from "@/components/workflow/WorkflowActionPanel";
import { WorkflowReconciler } from "@/components/workflow/WorkflowReconciler";
import { WorkflowReviewActions } from "@/components/workflow/WorkflowReviewActions";
import { WorkflowStartButton } from "@/components/workflow/WorkflowStartButton";
import { apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { CurrentUser } from "@/lib/session";
import type {
  DocumentRevision,
  DocumentationDraft,
  Encounter,
  KnowledgeEvidence,
  Page as ApiPage,
  Workflow,
} from "@/lib/types";

interface WorkflowSectionProps {
  encounter: Encounter;
  user: CurrentUser;
  /** The backend refuses to start a workflow without an intake record. */
  hasIntake: boolean;
}

/**
 * The AI documentation workflow attached to this encounter: generate a
 * draft, inspect its evidence, review it (approve / reject / regenerate),
 * and see the immutable revision history.
 *
 * Data comes from `GET /api/v1/encounters/{id}/workflow` (404 = none yet)
 * and `GET /api/v1/workflows/{id}/revisions`. Nothing is fabricated: any
 * field the API does not return is simply absent from the UI.
 */
export async function WorkflowSection({ encounter, user, hasIntake }: WorkflowSectionProps) {
  const workflowResult = await apiGet<Workflow>(
    `/api/v1/encounters/${encounter.id}/workflow`
  );

  const workflow = workflowResult.ok ? workflowResult.data : null;
  const isActiveEncounter =
    encounter.status === "scheduled" || encounter.status === "in_progress";
  const isAssignedDoctor = user.role === "doctor" && user.id === encounter.assigned_doctor_id;

  let revisions: DocumentRevision[] = [];
  if (workflow) {
    const revisionsResult = await apiGet<ApiPage<DocumentRevision>>(
      `/api/v1/workflows/${workflow.workflow_id}/revisions`,
      { limit: 20 }
    );
    if (revisionsResult.ok && revisionsResult.data) {
      revisions = [...revisionsResult.data.items].sort(
        (a, b) => b.version_number - a.version_number
      );
    }
  }

  return (
    <section className="section" aria-label="AI documentation workflow">
      {workflow?.needs_reconciliation && <WorkflowReconciler workflowId={workflow.workflow_id} />}
      <div className="section-head">
        <h2>AI documentation</h2>
        <div className="page-actions">
          {workflow && <span className="ai-mark">AI generated</span>}
          {workflow && <StatusBadge status={workflow.status} />}
        </div>
      </div>

      {!workflow && (
        <div className="section-body">
          {workflowResult.status === 404 ? (
            isActiveEncounter ? (
              hasIntake ? (
                <EmptyState
                  title="No AI draft yet"
                  body="Generate a documentation draft from this encounter's intake and recorded history. The draft requires human review before anything is persisted as a clinical document."
                  action={<WorkflowStartButton encounterId={encounter.id} />}
                />
              ) : (
                <EmptyState
                  title="Intake required before drafting"
                  body="An intake record must exist on this encounter before an AI documentation draft can be generated."
                />
              )
            ) : (
              <EmptyState
                title="No AI draft"
                body="This encounter is closed; a documentation workflow can only be started while it is scheduled or in progress."
              />
            )
          ) : (
            <EmptyState
              title="Workflow status unavailable"
              body={
                workflowResult.error?.message ??
                "The workflow service did not respond. The rest of the encounter is unaffected."
              }
            />
          )}
        </div>
      )}

      {workflow && (
        <>
          <WorkflowBody
            workflow={workflow}
            canDecide={isAssignedDoctor}
            canReject={user.role === "admin" || isAssignedDoctor}
            canExecuteActions={isAssignedDoctor}
          />
          {workflow.knowledge_evidence && (
            <EvidenceBlock evidence={workflow.knowledge_evidence} />
          )}
          {revisions.length > 0 && <RevisionBlock revisions={revisions} />}
        </>
      )}
    </section>
  );
}

function WorkflowBody({
  workflow,
  canDecide,
  canReject,
  canExecuteActions,
}: {
  workflow: Workflow;
  canDecide: boolean;
  canReject: boolean;
  canExecuteActions: boolean;
}) {
  const awaitingReview = workflow.status === "waiting_for_human_review";
  const inFlight = workflow.status === "created" || workflow.status === "running";
  const completed = workflow.status === "completed";

  return (
    <div className="review-grid">
      <div className="review-main">
        {workflow.documentation_draft ? (
          <DraftView draft={workflow.documentation_draft} />
        ) : inFlight ? (
          <p className="muted" role="status">
            Generating the draft… reload the page to see the result.
          </p>
        ) : (
          <p className="muted">No draft content is attached to this workflow.</p>
        )}

        {workflow.documentation_draft?.missing_information.length ? (
          <p className="alert alert-info">
            Missing information: {workflow.documentation_draft.missing_information.join(", ")}
          </p>
        ) : null}

        {workflow.documentation_draft?.document_insufficient && (
          <p className="alert alert-error" role="alert">
            The generator flagged this draft as insufficiently grounded in the available record.
            Review the evidence below before approving.
          </p>
        )}
      </div>

      <aside className="review-rail" aria-label="Review">
        <div className="rail-group">
          <span className="rail-label">State</span>
          <div>
            <StatusBadge status={workflow.status} />
          </div>
          {workflow.current_stage && (
            <span className="mono cell-muted">stage: {workflow.current_stage}</span>
          )}
          {workflow.updated_at && (
            <span className="field-hint">Updated {formatDateTime(workflow.updated_at)}</span>
          )}
        </div>

        {awaitingReview && (canDecide || canReject) && (
          <WorkflowReviewActions
            workflowId={workflow.workflow_id}
            canDecide={canDecide}
            canReject={canReject}
            regenerationAttempt={workflow.regeneration_attempt}
            maxRegenerationAttempts={workflow.max_regeneration_attempts}
            regenerationLimitReached={workflow.regeneration_limit_reached}
          />
        )}

        {awaitingReview && !canDecide && !canReject && (
          <p className="field-hint">Only the assigned doctor can approve or regenerate.</p>
        )}

        {completed && workflow.clinical_document_id && (
          <div className="rail-group">
            <span className="rail-label">Result</span>
            <p className="field-hint">
              Approved draft persisted as a clinical document (drafted — finalize it from the
              document page).
            </p>
            <Link href={`/dashboard/documents/${workflow.clinical_document_id}`}>
              Open clinical document
            </Link>
          </div>
        )}

        {completed && (
          <WorkflowActionPanel workflowId={workflow.workflow_id} canExecute={canExecuteActions} />
        )}

        {workflow.status === "rejected" && (
          <p className="field-hint">
            This workflow was rejected and is closed. The draft was not persisted.
          </p>
        )}

        {workflow.status === "failed" && (
          <p className="field-hint">
            The workflow failed before producing a reviewable draft. Check the audit trail for the
            recorded failure.
          </p>
        )}

        {workflow.documentation_draft && (
          <div className="rail-group">
            <span className="rail-label">Generation</span>
            <dl className="dl">
              {workflow.documentation_draft.llm_model && (
                <>
                  <dt>Model</dt>
                  <dd className="mono">{workflow.documentation_draft.llm_model}</dd>
                </>
              )}
              {workflow.documentation_draft.prompt_version && (
                <>
                  <dt>Prompt</dt>
                  <dd className="mono">{workflow.documentation_draft.prompt_version}</dd>
                </>
              )}
            </dl>
          </div>
        )}
      </aside>
    </div>
  );
}

function DraftView({ draft }: { draft: DocumentationDraft }) {
  if (draft.sections.length === 0) {
    return <p className="doc-content">{draft.content}</p>;
  }
  return (
    <div>
      {draft.sections.map((section) => (
        <div className="draft-section" key={section.name}>
          <h3>
            {section.name.replace(/_/g, " ")}
            <span className="provenance provenance-ai">
              {section.provenance.replace(/_/g, " ")}
            </span>
          </h3>
          <p className="doc-content">{section.text}</p>
        </div>
      ))}
    </div>
  );
}

function EvidenceBlock({ evidence }: { evidence: KnowledgeEvidence }) {
  return (
    <div className="section-sub">
      <div className="section-head">
        <h2>Source evidence</h2>
        <span className="section-meta">
          {evidence.passages.length} passage{evidence.passages.length === 1 ? "" : "s"}
          {evidence.query && (
            <>
              {" "}
              · query <span className="mono">{evidence.query}</span>
            </>
          )}
        </span>
      </div>
      {!evidence.evidence_found || evidence.passages.length === 0 ? (
        <p className="field-hint">
          No relevant hospital protocol was found for this case. Passages below the relevance
          threshold are not used or shown.
        </p>
      ) : (
        <ol className="evidence-list">
          {evidence.passages.map((passage) => (
            <li className="evidence-item" key={passage.chunk_id}>
              <div className="evidence-title">
                {passage.title}
                {passage.section ? ` — ${passage.section}` : ""}
              </div>
              <div className="evidence-meta">
                <span className="mono">{passage.source_reference}</span>
                {passage.final_rank !== null && <> · rank {passage.final_rank}</>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function RevisionBlock({ revisions }: { revisions: DocumentRevision[] }) {
  return (
    <div className="section-sub">
      <div className="section-head">
        <h2>Revisions</h2>
        <span className="section-meta">{revisions.length} version(s)</span>
      </div>
      <ol className="revision-list">
        {revisions.map((revision, index) => (
          <li className="revision-item" key={revision.id}>
            <span>
              <span className="revision-id">v{revision.version_number}</span>
              {index === 0 && <span className="field-hint"> · current</span>}
              {revision.reviewer_feedback && (
                <span className="field-hint"> · feedback: {revision.reviewer_feedback}</span>
              )}
            </span>
            <span className="cell-muted">{formatDateTime(revision.created_at)}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}
