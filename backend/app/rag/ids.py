"""Deterministic chunk identifiers.

Re-ingesting the same ``(document_id, version, chunk_index)`` must produce
the same logical chunk id so upserts replace rather than duplicate.
"""

from __future__ import annotations

import hashlib
import uuid

_CHUNK_NAMESPACE = uuid.UUID("7c2d1e8a-4f3b-4a6e-9c11-0b8d2a5e6f70")


def make_chunk_id(document_id: str, version: str, chunk_index: int) -> str:
    """Return a UUID5 string stable for the logical chunk triple."""

    if chunk_index < 0:
        raise ValueError("chunk_index must be >= 0")
    name = f"{document_id.strip()}::{version.strip()}::{chunk_index}"
    return str(uuid.uuid5(_CHUNK_NAMESPACE, name))


def content_sha256(text: str) -> str:
    """SHA-256 of a chunk's exact text (AUD-021)."""

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def qdrant_point_id(chunk_id: str, generation: str = "") -> str:
    """The storage id of one generation's copy of a chunk (AUD-021).

    The logical ``chunk_id`` (what citations name) is stable across
    re-ingestion; each generation stores its own copy under a distinct id so
    the new generation can be written and verified while the old one is
    still serving. Chunks written before generations keep their old id.
    """

    if not generation:
        return str(uuid.UUID(chunk_id))
    return str(uuid.uuid5(_CHUNK_NAMESPACE, f"{uuid.UUID(chunk_id)}::{generation}"))
