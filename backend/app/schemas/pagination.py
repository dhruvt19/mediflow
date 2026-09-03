"""Shared limit/offset pagination primitives.

Every Phase 2 list endpoint uses this same convention (Phase 2 spec
Section 7: "pick one and be consistent") — no endpoint uses cursor-based
pagination or returns an unbounded list.
"""

from __future__ import annotations

from typing import Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel

DEFAULT_LIMIT = 20
MAX_LIMIT = 100

ItemT = TypeVar("ItemT")


class PaginationParams(BaseModel):
    """Validated ``limit``/``offset`` query parameters."""

    limit: int
    offset: int


def pagination_params(
    limit: int = Query(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> PaginationParams:
    return PaginationParams(limit=limit, offset=offset)


class Page(BaseModel, Generic[ItemT]):
    """A single page of results plus enough metadata to fetch the next
    one, or to render pagination controls."""

    items: list[ItemT]
    total: int
    limit: int
    offset: int
