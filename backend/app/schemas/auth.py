"""Authentication API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.security.oidc import MAX_ID_TOKEN_LENGTH, MAX_NONCE_LENGTH


class Token(BaseModel):
    """Response body returned on successful login."""

    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 scheme name, not a secret


class OidcExchangeRequest(BaseModel):
    """An ID token from the identity provider, exchanged for a session (AUD-038).

    The BFF sends the ID token it received from the token endpoint and the
    nonce it put in the authorization request. Validation errors never echo
    the token: ``id_token`` is a credential field for the error sanitizer.
    """

    id_token: str = Field(min_length=1, max_length=MAX_ID_TOKEN_LENGTH, repr=False)
    nonce: str = Field(min_length=1, max_length=MAX_NONCE_LENGTH, repr=False)
