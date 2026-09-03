"""Authentication API schemas."""

from __future__ import annotations

from pydantic import BaseModel


class Token(BaseModel):
    """Response body returned on successful login."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 scheme name, not a secret
