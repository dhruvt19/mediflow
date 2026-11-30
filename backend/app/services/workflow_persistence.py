"""Domain rows a workflow checkpoint implies: draft revisions and the document.

Used on the normal path (a started workflow's first revision, the clinical
document of an approved draft) and to repair a checkpoint whose rows are
missing after a crash between the checkpoint and its database writes (BE-17).
The orchestration service decides when to write and holds the workflow lock;
this class only knows what to write and whether it is already there.
"""

from __future__ import annotations

import uuid

from langgraph.types import StateSnapshot

from app.core.exceptions import ClinicalDocumentNotFoundError, WorkflowDraftInvalidError
from app.core.observability import trace_scope
from app.models.document_revision import DocumentRevision
from app.models.encounter import Encounter
from app.models.enums import ClinicalDocumentType
from app.models.user import User
from app.orchestration.state import ReviewDecision
from app.schemas.clinical_document import ClinicalDocumentCreate
from app.services.clinical_document_service import ClinicalDocumentService
from app.services.document_revision_service import DocumentRevisionService
from app.services.workflow_graph import WorkflowGraph
from app.services.workflow_views import (
    draft_dict_from_revision,
    is_assigned_doctor,
    is_real_draft,
    is_waiting_for_review,
    uuid_or_none,
)

__all__ = ["WorkflowDraftPersistence"]


class WorkflowDraftPersistence:
    """Persist (or detect missing) draft revisions and approved documents."""

    def __init__(
        self,
        *,
        graph: WorkflowGraph,
        revisions: DocumentRevisionService,
        clinical_documents: ClinicalDocumentService,
    ) -> None:
        self._graph = graph
        self._revisions = revisions
        self._clinical_documents = clinical_documents

    def needs_compensating_revision(self, snapshot: StateSnapshot) -> bool:
        """A real draft is checkpointed but no revision row records it."""

        values = snapshot.values or {}
        workflow_id = uuid_or_none(values.get("workflow_id"))
        if workflow_id is None:
            return False
        if self._revisions.latest_for_workflow(workflow_id) is not None:
            return False
        return is_real_draft(values.get("documentation_context"))

    def persist_revision_from_snapshot(
        self,
        snapshot: StateSnapshot,
        *,
        current_user: User,
        source_revision_id: uuid.UUID | None = None,
        reviewer_feedback: str | None = None,
    ) -> DocumentRevision | None:
        """Record the checkpointed draft as a revision; ``None`` for no real draft."""

        values = snapshot.values or {}
        draft = values.get("documentation_context")
        if not is_real_draft(draft):
            return None
        workflow_id = uuid.UUID(str(values["workflow_id"]))
        encounter_id = uuid.UUID(str(values["encounter_id"]))
        return self._revisions.persist_generated_draft(
            workflow_id=workflow_id,
            encounter_id=encounter_id,
            generation_attempt=0,
            draft=draft if isinstance(draft, dict) else {},
            source_revision_id=source_revision_id,
            reviewer_feedback=reviewer_feedback,
            reviewer_id=current_user.id if reviewer_feedback else None,
        )

    def needs_compensating_persist(
        self, snapshot: StateSnapshot, *, current_user: User, encounter: Encounter
    ) -> bool:
        """An approved real draft whose clinical document is missing or misplaced.

        Only the assigned doctor's view can repair it, as before.
        """

        if not self._approved_real_draft(snapshot, current_user=current_user, encounter=encounter):
            return False
        document_id = uuid_or_none((snapshot.values or {}).get("clinical_document_id"))
        if document_id is None:
            return True
        try:
            document = self._clinical_documents.get_document(document_id, current_user=current_user)
        except ClinicalDocumentNotFoundError:
            return True
        return document.encounter_id != encounter.id

    @staticmethod
    def _approved_real_draft(
        snapshot: StateSnapshot, *, current_user: User, encounter: object
    ) -> bool:
        values = snapshot.values or {}
        return (
            is_assigned_doctor(current_user, encounter)
            and not is_waiting_for_review(snapshot)
            and values.get("human_review_decision") == ReviewDecision.APPROVE.value
            and is_real_draft(values.get("documentation_context"))
        )

    def persist_approved_draft(
        self, snapshot: StateSnapshot, *, encounter_id: uuid.UUID, current_user: User
    ) -> uuid.UUID:
        """Create the clinical document for the approved draft, once.

        An existing document for this encounter is reused. The new document's
        id is checkpointed and linked to the revision it was made from.
        """

        values = snapshot.values or {}
        workflow_id = uuid.UUID(str(values["workflow_id"]))
        latest = self._revisions.latest_for_workflow(workflow_id)
        draft = (
            draft_dict_from_revision(latest)
            if latest is not None
            else values.get("documentation_context")
        )
        if not is_real_draft(draft):
            raise WorkflowDraftInvalidError()

        existing_id = uuid_or_none(values.get("clinical_document_id"))
        if existing_id is not None:
            try:
                existing = self._clinical_documents.get_document(
                    existing_id, current_user=current_user
                )
            except ClinicalDocumentNotFoundError:
                pass
            else:
                if existing.encounter_id == encounter_id:
                    return existing.id

        content = str(draft.get("content") or "").strip()
        if not content:
            raise WorkflowDraftInvalidError("The generated draft has no content to persist.")
        try:
            document_type = ClinicalDocumentType(str(draft.get("document_type") or "soap_note"))
        except ValueError as exc:
            raise WorkflowDraftInvalidError(
                "The generated draft has an invalid document type."
            ) from exc

        payload = ClinicalDocumentCreate(document_type=document_type, content=content)
        document = self._clinical_documents.create_document(
            encounter_id,
            payload,
            current_user=current_user,
            correlation_id=values.get("correlation_id"),
        )
        with trace_scope(correlation_id=values.get("correlation_id"), workflow_id=str(workflow_id)):
            self._graph.update_state(
                {"clinical_document_id": str(document.id)}, workflow_id=workflow_id
            )
        revision = latest or self._revisions.latest_for_workflow(workflow_id)
        if revision is not None:
            self._revisions.link_clinical_document(revision, document.id)
        return document.id
