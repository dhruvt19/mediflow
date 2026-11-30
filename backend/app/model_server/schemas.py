"""Wire contract of the model server, shared by the server and its API-side client.

Requests are strict (unknown fields are refused). Responses ignore unknown
fields, so a newer server can add metadata without breaking an older client.
Scores and vector components must be finite numbers.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

EmbeddingKind = Literal["query", "document"]


class EmbedRequest(BaseModel):
    """Texts to embed. ``query`` texts get the model's query instruction, if any."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    texts: list[str] = Field(min_length=1)
    kind: EmbeddingKind


class EmbedResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    model: str = Field(min_length=1)
    dimension: int = Field(gt=0)
    vectors: list[list[FiniteFloat]]


class RerankRequest(BaseModel):
    """Passages to score against one query, returned in input order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(min_length=1)
    passages: list[str] = Field(min_length=1)


class RerankResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    model: str = Field(min_length=1)
    scores: list[FiniteFloat]


class StatusResponse(BaseModel):
    status: str


class ErrorResponse(BaseModel):
    """Error body: a stable code and a message that never echoes request text."""

    error_code: str
    message: str
