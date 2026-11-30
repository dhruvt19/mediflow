"""Local identity-provider stand-in for single sign-on tests (AUD-038).

An RSA key generated in the test process signs ID tokens with PyJWT, and
:class:`StaticKeySource` hands the verifier the matching public key, so no
test reaches a network or a real identity provider.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWK
from jwt.algorithms import RSAAlgorithm

from app.security.oidc import (
    OidcFailure,
    OidcTokenError,
    OidcTokenVerifier,
    OidcVerifierPolicy,
    SigningKeySource,
)

ISSUER = "https://idp.test.example/realms/mediflow"
CLIENT_ID = "mediflow-bff"
KEY_ID = "test-key-1"
NONCE = "n0nce-Value_for-the-test-flow-0123456789ab"
SUBJECT = "idp-subject-0001"

#: Pass as a claim override to leave that claim out of the token.
OMIT = object()


def generate_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def public_jwk(private_key: rsa.RSAPrivateKey, *, kid: str = KEY_ID) -> PyJWK:
    data = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    data.update({"kid": kid, "alg": "RS256", "use": "sig"})
    return PyJWK(data)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class StaticKeySource:
    """A JWKS stand-in: keys by ``kid``, and a record of every lookup."""

    def __init__(self, *keys: PyJWK) -> None:
        self._keys = {key.key_id: key for key in keys}
        self.lookups = 0

    def signing_key_for(self, id_token: str) -> PyJWK:
        self.lookups += 1
        kid = jwt.get_unverified_header(id_token).get("kid")
        try:
            return self._keys[kid]
        except KeyError:
            raise OidcTokenError(OidcFailure.SIGNING_KEY) from None


@dataclass
class IdTokenFactory:
    """Mint ID tokens as the identity provider would, with per-test overrides."""

    private_key: rsa.RSAPrivateKey
    email: str = "doctor@mediflow.example.com"
    subject: str = SUBJECT
    kid: str = KEY_ID
    extra_headers: dict[str, Any] = field(default_factory=dict)

    def claims(self, **overrides: Any) -> dict[str, Any]:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "sub": self.subject,
            "aud": CLIENT_ID,
            "iat": now,
            "exp": now + 300,
            "nonce": NONCE,
            "email": self.email,
            "email_verified": True,
            "amr": ["pwd", "mfa"],
            # RSA signatures are deterministic: without a unique claim, two
            # tokens minted in the same second would be byte-identical.
            "jti": uuid.uuid4().hex,
        }
        claims.update(overrides)
        return {name: value for name, value in claims.items() if value is not OMIT}

    def token(self, **overrides: Any) -> str:
        return self.sign(self.claims(**overrides))

    def sign(
        self,
        claims: dict[str, Any],
        *,
        algorithm: str = "RS256",
        key: Any = None,
        headers: dict[str, Any] | None = None,
    ) -> str:
        return jwt.encode(
            claims,
            key if key is not None else self.private_key,
            algorithm=algorithm,
            headers={"kid": self.kid, **self.extra_headers, **(headers or {})},
        )

    def unsigned(self, **overrides: Any) -> str:
        """``alg: none``: a token with no signature at all."""

        header = {"alg": "none", "typ": "JWT", "kid": self.kid}
        payload = self.claims(**overrides)
        return f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(payload).encode())}."

    def hmac_with_public_key(self, **overrides: Any) -> str:
        """The algorithm-confusion attack: HS256 keyed with the RSA public key."""

        secret = self.private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        header = {"alg": "HS256", "typ": "JWT", "kid": self.kid}
        signing_input = (
            f"{_b64(json.dumps(header).encode())}."
            f"{_b64(json.dumps(self.claims(**overrides)).encode())}"
        )
        signature = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
        return f"{signing_input}.{_b64(signature)}"


def make_verifier(
    key_source: SigningKeySource, *, policy: OidcVerifierPolicy | None = None
) -> OidcTokenVerifier:
    return OidcTokenVerifier(
        issuer=ISSUER, client_id=CLIENT_ID, key_source=key_source, policy=policy
    )
