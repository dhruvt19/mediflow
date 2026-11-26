"""Stage 3 preservation invariants for audit findings A02 and A10.

These tests restate the two retained audit reproductions
(``reproduce_ingestion_loss.py`` and ``reproduce_file_loss.py``) as
assertions of the *desired* invariant instead of demonstrations of loss:

* A02 - a failed re-ingestion must leave the last usable corpus retrievable
  from both indexes, unchanged.
* A10 - a failed attachment deletion (row, audit or commit failure) must never
  remove bytes that a surviving catalogue row still describes; a failed upload
  must not leave an unreferenced object behind.

Everything runs in memory against the real service methods. Component wiring
lives only in the ``_KnowledgeStack`` and ``_FileStack`` helpers so the
assertions themselves never change between the failing and the fixed code.
"""

from __future__ import annotations

import io
import uuid
from contextlib import suppress
from types import SimpleNamespace

import pytest

from app.core.exceptions import KnowledgeEmbeddingError
from app.rag.embeddings import HashEmbeddingService
from app.rag.generations import InMemoryGenerationRegistry
from app.rag.hybrid import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.models import IngestionReport, SourceDocument
from app.rag.retrievers import LexicalRetriever, SemanticRetriever
from app.services.file_storage import StoredObject
from app.services.patient_file_service import PatientFileService
from tests.rag_fakes import InMemoryLexicalIndex, InMemorySemanticIndex

ORIGINAL_TEXT = "## PPE\n\nGown and gloves for contact isolation of C. difficile.\n"
REPLACEMENT_TEXT = "## PPE\n\nRevised gown and gloves guidance for contact isolation.\n"
QUERY = "gown gloves contact isolation"


class _SwitchableEmbeddings(HashEmbeddingService):
    """Deterministic test embeddings that can be made to fail on demand."""

    def __init__(self) -> None:
        super().__init__()
        self.fail = False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.fail:
            raise KnowledgeEmbeddingError()
        return super().embed_documents(texts)


def _document(text: str, *, version: str = "1.0") -> SourceDocument:
    return SourceDocument(
        document_id="contact-isolation-sop",
        title="Contact Isolation SOP",
        source="synthetic-hospital-knowledge",
        document_type="protocol",
        version=version,
        effective_date="2026-01-01",
        category="infection-control",
        department="infection-control",
        tags=("test",),
        text=text,
        relative_path="contact-isolation-sop.md",
    )


class _KnowledgeStack:
    """The only place that knows how ingestion and retrieval are wired."""

    def __init__(self) -> None:
        self.semantic = InMemorySemanticIndex()
        self.lexical = InMemoryLexicalIndex()
        self.embeddings = _SwitchableEmbeddings()
        self.generations = InMemoryGenerationRegistry()

    def ingest(self, documents: list[SourceDocument]) -> IngestionReport:
        return IngestionService(
            self.semantic, self.lexical, self.embeddings, generations=self.generations
        ).ingest_documents(documents)

    def visible_texts(self) -> dict[str, list[str]]:
        """What each backend would serve to a reader right now."""
        retriever = HybridRetriever(
            SemanticRetriever(self.semantic, HashEmbeddingService()),
            LexicalRetriever(self.lexical),
            generations=self.generations,
            embedding_model="hash-embedding-test",
            embedding_dimension=384,
            rrf_k=60,
            query_max_length=500,
        )
        return {
            strategy: [
                passage.text
                for passage in retriever.retrieve(QUERY, top_k=5, strategy=strategy).results
            ]
            for strategy in ("semantic", "lexical")
        }


def _established_stack() -> tuple[_KnowledgeStack, dict[str, list[str]]]:
    stack = _KnowledgeStack()
    assert stack.ingest([_document(ORIGINAL_TEXT)]).success
    before = stack.visible_texts()
    assert before["semantic"] and before["lexical"], "baseline corpus must be retrievable"
    assert all("C. difficile" in text for texts in before.values() for text in texts)
    return stack, before


def test_a02_embedding_failure_preserves_previous_corpus() -> None:
    stack, before = _established_stack()
    stack.embeddings.fail = True

    # A real update: an identical replay need not embed anything at all.
    with pytest.raises(KnowledgeEmbeddingError):
        stack.ingest([_document(REPLACEMENT_TEXT)])

    assert stack.visible_texts() == before


@pytest.mark.parametrize("failing_backend", ["semantic", "lexical"])
def test_a02_partial_backend_failure_preserves_previous_corpus(failing_backend: str) -> None:
    stack, before = _established_stack()
    getattr(stack, failing_backend).fail_upsert = True

    report: IngestionReport | None = None
    with suppress(Exception):
        report = stack.ingest([_document(REPLACEMENT_TEXT)])

    assert report is None or not report.success
    # Neither the replacement nor an empty/mixed corpus may become visible.
    assert stack.visible_texts() == before


# --- A10 attachment deletion and upload ------------------------------------


class _InjectedFailure(RuntimeError):
    pass


class _MemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def store(self, stream, *, filename: str, max_bytes: int) -> StoredObject:  # noqa: ANN001
        data = stream.read()
        name = f"{uuid.uuid4().hex}.pdf"
        self.objects[name] = data
        return StoredObject(stored_filename=name, size_bytes=len(data), sha256="0" * 64)

    def exists(self, stored_filename: str) -> bool:
        return stored_filename in self.objects

    def delete(self, stored_filename: str) -> None:
        self.objects.pop(stored_filename, None)

    def iter_chunks(self, stored_filename: str):  # noqa: ANN201
        yield self.objects[stored_filename]


class _Rows:
    def __init__(self, record: SimpleNamespace | None) -> None:
        self.rows = {record.id: record} if record is not None else {}
        self.fail_delete = False
        self.fail_create = False

    def get_by_id(self, file_id: uuid.UUID) -> SimpleNamespace | None:
        return self.rows.get(file_id)

    def delete(self, row: SimpleNamespace) -> None:
        if self.fail_delete:
            raise _InjectedFailure("row deletion failed")
        self.rows.pop(row.id, None)

    def create(self, **values: object) -> SimpleNamespace:
        if self.fail_create:
            raise _InjectedFailure("row creation failed")
        row = SimpleNamespace(id=uuid.uuid4(), **values)
        self.rows[row.id] = row
        return row


class _Audit:
    def __init__(self) -> None:
        self.fail = False
        self.events: list[dict[str, object]] = []

    def record(self, **event: object) -> None:
        if self.fail:
            raise _InjectedFailure("audit write failed")
        self.events.append(event)


class _Jobs:
    """Deletion-job repository stand-in: jobs only exist if the caller commits."""

    def __init__(self) -> None:
        self.jobs: list[dict[str, object]] = []

    def enqueue(self, **values: object) -> SimpleNamespace:
        job = SimpleNamespace(id=uuid.uuid4(), **values)
        self.jobs.append(values)
        return job


class _FileStack:
    """The only place that knows how the attachment service is wired."""

    def __init__(self, *, with_existing_file: bool = True) -> None:
        self.storage = _MemoryStorage()
        self.user = SimpleNamespace(id=uuid.uuid4())
        self.patient_id = uuid.uuid4()
        self.record: SimpleNamespace | None = None
        if with_existing_file:
            self.record = SimpleNamespace(
                id=uuid.uuid4(),
                patient_id=self.patient_id,
                stored_filename="existing-object.pdf",
                category=SimpleNamespace(value="lab_report"),
                size_bytes=4,
                sha256="0" * 64,
            )
            self.storage.objects[self.record.stored_filename] = b"%PDF"
        self.rows = _Rows(self.record)
        self.audit = _Audit()
        self.jobs = _Jobs()
        service = PatientFileService.__new__(PatientFileService)
        service._deletions = self.jobs  # noqa: SLF001
        service._storage = self.storage  # noqa: SLF001
        service._files = self.rows  # noqa: SLF001
        service._audit = self.audit  # noqa: SLF001
        service._access = SimpleNamespace(  # noqa: SLF001
            require_read=lambda *_a, **_k: None, may_read=lambda *_a, **_k: True
        )
        service._references = SimpleNamespace(  # noqa: SLF001
            require_encounter_for_patient=lambda *_a, **_k: None
        )
        service._allowed_content_types = {"application/pdf"}  # noqa: SLF001
        service._max_size_bytes = 1024  # noqa: SLF001
        self.service = service

    def delete(self) -> None:
        assert self.record is not None
        self.service.delete_file(self.record.id, current_user=self.user)

    def upload(self) -> None:
        self.service.upload_file(
            self.patient_id,
            meta=SimpleNamespace(
                category=SimpleNamespace(value="lab_report"),
                encounter_id=None,
                description=None,
                original_filename="report.pdf",
            ),
            content_type="application/pdf",
            stream=io.BytesIO(b"%PDF-new"),
            current_user=self.user,
        )

    def commit_failed(self) -> None:
        """The caller's commit raised: nothing the transaction did is durable."""


def test_a10_row_deletion_failure_keeps_bytes_of_surviving_row() -> None:
    stack = _FileStack()
    stack.rows.fail_delete = True

    with pytest.raises(_InjectedFailure):
        stack.delete()

    assert stack.record is not None
    assert stack.rows.get_by_id(stack.record.id) is not None
    assert stack.storage.exists(stack.record.stored_filename)


def test_a10_audit_failure_keeps_bytes_for_rolled_back_deletion() -> None:
    stack = _FileStack()
    stack.audit.fail = True

    with pytest.raises(_InjectedFailure):
        stack.delete()

    # The transaction rolls back, so the row survives; its bytes must too.
    assert stack.record is not None
    assert stack.storage.exists(stack.record.stored_filename)


def test_a10_commit_failure_keeps_bytes_for_rolled_back_deletion() -> None:
    stack = _FileStack()

    stack.delete()
    stack.commit_failed()

    assert stack.record is not None
    assert stack.storage.exists(stack.record.stored_filename)


def test_a10_upload_audit_failure_leaves_no_unreferenced_object() -> None:
    stack = _FileStack(with_existing_file=False)
    stack.audit.fail = True

    with pytest.raises(_InjectedFailure):
        stack.upload()

    # The row is rolled back with the failed transaction; no published object
    # may remain that no committed row describes.
    assert stack.storage.objects == {}
