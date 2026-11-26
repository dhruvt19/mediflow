"""Content fingerprints for knowledge-generation validation (Stage 3).

``content_sha256`` covers everything a reader can observe about a chunk (text
and every metadata field), so a read-back that matches the manifest proves the
index holds exactly what was staged. ``manifest_sha256`` identifies a whole
snapshot, including the embedding model, so replaying an identical snapshot
can be recognized without writing anything.
"""

from __future__ import annotations

import hashlib
import json

from app.rag.models import DocumentChunk


def chunk_content_sha256(chunk: DocumentChunk) -> str:
    canonical = {
        "chunk_id": chunk.chunk_id,
        "document_id": chunk.document_id,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "title": chunk.title,
        "section": chunk.section,
        "document_type": chunk.document_type,
        "category": chunk.category,
        "department": chunk.department,
        "version": chunk.version,
        "effective_date": chunk.effective_date,
        "source": chunk.source,
        "tags": list(chunk.tags),
        "source_reference": chunk.source_reference,
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def manifest_sha256(manifest: dict[str, str], *, embedding_model: str, dimension: int) -> str:
    digest = hashlib.sha256()
    digest.update(f"{embedding_model}\n{dimension}\n".encode())
    for chunk_id in sorted(manifest):
        digest.update(f"{chunk_id} {manifest[chunk_id]}\n".encode())
    return digest.hexdigest()
