"""Deterministic chunk identifiers.

Re-ingesting the same ``(document_id, version, chunk_index)`` must produce
the same logical chunk id so upserts replace rather than duplicate.
"""

from __future__ import annotations

import uuid

_CHUNK_NAMESPACE = uuid.UUID("7c2d1e8a-4f3b-4a6e-9c11-0b8d2a5e6f70")


def make_chunk_id(document_id: str, version: str, chunk_index: int) -> str:
    """Return a UUID5 string stable for the logical chunk triple."""

    if chunk_index < 0:
        raise ValueError("chunk_index must be >= 0")
    name = f"{document_id.strip()}::{version.strip()}::{chunk_index}"
    return str(uuid.uuid5(_CHUNK_NAMESPACE, name))


def qdrant_point_id(chunk_id: str) -> str:
    """Qdrant accepts UUID point ids; chunk ids are already UUID5 strings."""

    return str(uuid.UUID(chunk_id))
