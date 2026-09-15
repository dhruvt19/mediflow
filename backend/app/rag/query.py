"""Deterministic query preparation. No LLM rewriting or expansion."""

from __future__ import annotations

import re

from app.core.exceptions import KnowledgeQueryInvalidError

_WHITESPACE = re.compile(r"\s+")
_MIN_QUERY_LENGTH = 3


def normalize_query(raw: str, *, max_length: int) -> str:
    if raw is None:
        raise KnowledgeQueryInvalidError("A query is required.")
    normalized = _WHITESPACE.sub(" ", raw).strip()
    if len(normalized) < _MIN_QUERY_LENGTH:
        raise KnowledgeQueryInvalidError(
            f"Query must be at least {_MIN_QUERY_LENGTH} characters after trimming."
        )
    if len(normalized) > max_length:
        raise KnowledgeQueryInvalidError(
            f"Query exceeds the maximum length of {max_length} characters."
        )
    return normalized


def validate_top_k(top_k: int, *, maximum: int) -> int:
    if top_k < 1:
        raise KnowledgeQueryInvalidError("top_k must be at least 1.")
    if top_k > maximum:
        raise KnowledgeQueryInvalidError(f"top_k must be at most {maximum}.")
    return top_k


def validate_candidate_k(candidate_k: int, *, maximum: int) -> int:
    if candidate_k < 1:
        raise KnowledgeQueryInvalidError("candidate_k must be at least 1.")
    if candidate_k > maximum:
        raise KnowledgeQueryInvalidError(f"candidate_k must be at most {maximum}.")
    return candidate_k
