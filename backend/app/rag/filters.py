"""Application-side metadata filter validation.

Callers pass structured fields. This module never accepts raw Qdrant
filter objects or Elasticsearch DSL.
"""

from __future__ import annotations

from app.core.exceptions import KnowledgeQueryInvalidError
from app.rag.models import RetrievalFilters

_ALLOWED_FILTER_KEYS = frozenset({"category", "document_type", "version", "department", "tags"})
_MAX_TAG_FILTERS = 8
_MAX_FILTER_VALUE_LENGTH = 64


def filters_from_mapping(raw: dict[str, object] | None) -> RetrievalFilters:
    if not raw:
        return RetrievalFilters()
    unknown = set(raw) - _ALLOWED_FILTER_KEYS
    if unknown:
        raise KnowledgeQueryInvalidError(
            f"Unsupported metadata filter(s): {', '.join(sorted(unknown))}."
        )

    category = _optional_str(raw.get("category"), "category")
    document_type = _optional_str(raw.get("document_type"), "document_type")
    version = _optional_str(raw.get("version"), "version")
    department = _optional_str(raw.get("department"), "department")
    tags = _optional_tags(raw.get("tags"))
    return RetrievalFilters(
        category=category,
        document_type=document_type,
        version=version,
        department=department,
        tags=tags,
    )


def _optional_str(value: object, field_name: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise KnowledgeQueryInvalidError(f"{field_name} filter must be a string.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > _MAX_FILTER_VALUE_LENGTH:
        raise KnowledgeQueryInvalidError(f"{field_name} filter is too long.")
    return cleaned


def _optional_tags(value: object) -> tuple[str, ...]:
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        raise KnowledgeQueryInvalidError("tags filter must be a string or a list of strings.")
    cleaned: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise KnowledgeQueryInvalidError("Each tag filter must be a string.")
        tag = item.strip()
        if not tag:
            continue
        if len(tag) > _MAX_FILTER_VALUE_LENGTH:
            raise KnowledgeQueryInvalidError("A tag filter is too long.")
        cleaned.append(tag)
    if len(cleaned) > _MAX_TAG_FILTERS:
        raise KnowledgeQueryInvalidError(f"At most {_MAX_TAG_FILTERS} tag filters are allowed.")
    return tuple(cleaned)
