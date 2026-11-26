"""Child process for Stage 3 crash-recovery acceptance (S03.08).

Run only by ``phase12_e2e/test_stage3_integrity.py`` inside an owned, disposable
environment. The child performs one real operation against the owned
PostgreSQL, Qdrant, Elasticsearch and file store, and *kills itself* with
``os._exit`` at one named boundary: no ``finally``, ``except`` or ``atexit``
handler runs, exactly like a crashed or killed worker. The parent then
inspects durable state and runs recovery in a fresh process context.

Exit status 137 means the crash point was reached; anything else is a failure.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from collections.abc import Callable
from typing import Any

import jwt

CRASH_EXIT = 137

KNOWLEDGE_BOUNDARIES = (
    "after_staging_row",
    "after_semantic_write",
    "after_lexical_write",
    "after_validation",
    "after_publish_commit",
)
DELETE_BOUNDARIES = ("delete_before_commit", "delete_after_commit", "delete_after_bytes")
UPLOAD_BOUNDARIES = ("upload_after_store", "upload_before_commit")


def _die() -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(CRASH_EXIT)


def _after(target: object, name: str) -> None:
    """Replace ``target.name`` with: call the original, then die."""
    original = getattr(target, name)

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        original(*args, **kwargs)
        _die()

    setattr(target, name, wrapper)


def stage3_document(version: str):  # noqa: ANN201 - shared with the parent test
    from app.rag.models import SourceDocument

    return SourceDocument(
        document_id="stage3-contact-isolation",
        title="Stage 3 Contact Isolation",
        source="synthetic-hospital-knowledge",
        document_type="sop",
        version=version,
        effective_date="2026-11-26",
        category="infection-control",
        department="infection-control",
        tags=("stage3",),
        text=(
            "## PPE\n\n"
            f"Version {version}: gown and gloves before entering contact isolation. "
            "Wash with soap and water after removing PPE.\n"
        ),
        relative_path="stage3.md",
    )


def knowledge_stack(collection: str, index: str):  # noqa: ANN201 - shared with the parent test
    """Real adapters scoped to one disposable collection/index, SQL registry."""
    from elasticsearch import Elasticsearch
    from qdrant_client import QdrantClient

    from app.db.session import SessionLocal
    from app.rag.embeddings import HashEmbeddingService
    from app.rag.generations import SqlGenerationRegistry
    from app.rag.infrastructure.elasticsearch_repository import ElasticsearchRepository
    from app.rag.infrastructure.qdrant_repository import QdrantRepository

    if not (collection.startswith("mediflow_test_") and index.startswith("mediflow_test_")):
        raise ValueError("Crash tests only touch disposable mediflow_test_* namespaces")
    token = jwt.encode(
        {"exp": int(time.time()) + 3600, "access": [{"collection": collection, "access": "rw"}]},
        os.environ["QDRANT_TEST_SIGNING_KEY"],
        algorithm="HS256",
    )
    qdrant_client = QdrantClient(
        url=os.environ["QDRANT_URL"], api_key=token, timeout=20, check_compatibility=False
    )
    es_client = Elasticsearch(
        os.environ["ELASTICSEARCH_URL"],
        basic_auth=(os.environ["ELASTICSEARCH_USERNAME"], os.environ["ELASTICSEARCH_PASSWORD"]),
        request_timeout=20,
    )
    semantic = QdrantRepository(qdrant_client, collection_name=collection, vector_size=384)
    lexical = ElasticsearchRepository(es_client, index_name=index)
    return semantic, lexical, HashEmbeddingService(), SqlGenerationRegistry(SessionLocal)


def run_knowledge(boundary: str, collection: str, index: str, version: str) -> int:
    from app.rag.ingestion import IngestionService

    semantic, lexical, embeddings, registry = knowledge_stack(collection, index)
    service = IngestionService(semantic, lexical, embeddings, generations=registry)
    targets: dict[str, tuple[object, str]] = {
        "after_staging_row": (registry, "create_staging"),
        "after_semantic_write": (semantic, "upsert"),
        "after_lexical_write": (lexical, "upsert"),
        "after_validation": (registry, "mark_validated"),
        "after_publish_commit": (registry, "publish"),
    }
    if boundary == "after_staging_row":
        # create_staging returns a value the caller needs; die after it commits.
        original: Callable[..., Any] = registry.create_staging

        def staged(*args: Any, **kwargs: Any) -> Any:
            original(*args, **kwargs)
            _die()

        registry.create_staging = staged  # type: ignore[method-assign]
    else:
        target, name = targets[boundary]
        _after(target, name)
    service.ingest_documents([stage3_document(version)])
    return 3  # the crash point was never reached


def run_attachment(boundary: str, *, user_id: str, subject_id: str) -> int:
    import io

    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.models.enums import PatientFileCategory
    from app.models.user import User
    from app.schemas.patient_file import PatientFileUploadMeta
    from app.services.file_storage import LocalFileStorage
    from app.services.patient_file_service import PatientFileService

    settings = get_settings()
    storage = LocalFileStorage(settings.file_storage_root)
    with SessionLocal() as session:
        user = session.get(User, uuid.UUID(user_id))
        assert user is not None
        service = PatientFileService(
            session,
            storage,
            max_size_bytes=settings.file_max_size_bytes,
            allowed_content_types=settings.file_allowed_content_types,
        )
        if boundary in DELETE_BOUNDARIES:
            job_id = service.delete_file(uuid.UUID(subject_id), current_user=user)
            if boundary == "delete_before_commit":
                session.flush()
                _die()
            session.commit()
            if boundary == "delete_after_commit":
                _die()
            _after(storage, "delete")
            service.process_deletion(job_id)
            return 3
        if boundary == "upload_after_store":
            _die_on = service._files  # noqa: SLF001 - the boundary is the row insert

            def crash_on_create(**_values: object) -> None:
                _die()

            _die_on.create = crash_on_create  # type: ignore[method-assign]
        service.upload_file(
            uuid.UUID(subject_id),
            meta=PatientFileUploadMeta(
                category=PatientFileCategory.LAB_RESULT, original_filename="crash.pdf"
            ),
            content_type="application/pdf",
            stream=io.BytesIO(b"%PDF-1.7 stage3 crash probe"),
            current_user=user,
        )
        session.flush()
        _die()
    return 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)
    knowledge = sub.add_parser("knowledge")
    knowledge.add_argument("boundary", choices=KNOWLEDGE_BOUNDARIES)
    knowledge.add_argument("--collection", required=True)
    knowledge.add_argument("--index", required=True)
    knowledge.add_argument("--version", required=True)
    attachment = sub.add_parser("attachment")
    attachment.add_argument("boundary", choices=DELETE_BOUNDARIES + UPLOAD_BOUNDARIES)
    attachment.add_argument("--user-id", required=True)
    attachment.add_argument("--subject-id", required=True)
    args = parser.parse_args()
    if os.environ.get("APP_ENV") != "test" or not os.environ.get("PHASE12_EPHEMERAL_RECEIPT"):
        raise SystemExit("Refusing to run outside an owned, receipt-bound test environment")
    if args.kind == "knowledge":
        return run_knowledge(args.boundary, args.collection, args.index, args.version)
    return run_attachment(args.boundary, user_id=args.user_id, subject_id=args.subject_id)


if __name__ == "__main__":
    raise SystemExit(main())
