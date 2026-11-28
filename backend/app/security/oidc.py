"""Verification of OpenID Connect ID tokens for single sign-on (AUD-038).

The Next.js BFF runs the Authorization Code flow with PKCE against the
identity provider (IdP) and passes the API only the ID token it received and
the nonce it put in the authorization request. :class:`OidcTokenVerifier`
decides whether that ID token proves who the user is:

* the signature verifies with a key from the IdP's JWKS document, using only
  the configured asymmetric algorithms. A token whose header names ``none``,
  an ``HS*`` algorithm or anything else not allowed is refused before any key
  is looked up;
* ``iss`` is the configured issuer, ``aud`` contains our client id, and
  ``azp`` is our client id when present (and must be present when the token
  has several audiences, OIDC Core 3.1.3.7);
* ``exp``, ``iat`` and ``nbf`` hold, within the configured clock skew;
* ``nonce`` equals the nonce the BFF sent (compared in constant time);
* ``email`` is present and ``email_verified`` is true;
* with ``OIDC_REQUIRE_MFA``, ``amr`` names at least one of the configured
  second-factor methods.

Amazon Cognito ID tokens carry no ``amr`` claim. A Cognito user pool with
``mfa_configuration = "ON"`` (``deploy/terraform/modules/cognito``) enforces
MFA on every sign-in itself, so ``OIDC_REQUIRE_MFA=false`` is acceptable only
with such an enforcing pool (see ``docs/operations/SSO.md``).

Failures raise :class:`OidcTokenError` with a closed reason code that is safe
to log. No error message ever contains token content.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Final, Protocol, Self
from urllib.parse import urlsplit

import jwt
from jwt import PyJWK, PyJWKClient

from app.core.config import Settings

#: The only signature algorithms an ID token may use (the settings validator
#: allows the same set). Symmetric ``HS*`` would let anyone holding the client
#: secret mint tokens, and ``none`` is no signature at all.
ASYMMETRIC_ALGORITHMS: Final[frozenset[str]] = frozenset(
    {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512"}
)
#: ID tokens are a few kilobytes; anything larger is refused unparsed.
MAX_ID_TOKEN_LENGTH: Final = 16_384
#: Longest nonce the API accepts; the BFF sends 43 characters.
MAX_NONCE_LENGTH: Final = 512
#: ``users.oidc_issuer``, ``users.oidc_subject`` and ``users.email`` are 255 long.
MAX_IDENTITY_CLAIM_LENGTH: Final = 255
#: Network deadline for one JWKS fetch.
JWKS_TIMEOUT_SECONDS: Final = 5.0
#: How long a fetched JWK set is reused before it is fetched again.
JWKS_CACHE_SECONDS: Final = 300.0

_REQUIRED_CLAIMS: Final = ("iss", "sub", "aud", "exp", "iat")


class OidcFailure(str, Enum):
    """Why an ID token was refused. Values are log-safe codes, never claim values."""

    MALFORMED = "malformed"
    ALGORITHM = "algorithm"
    SIGNING_KEY = "signing_key"
    SIGNATURE = "signature"
    ISSUER = "issuer"
    AUDIENCE = "audience"
    AUTHORIZED_PARTY = "authorized_party"
    EXPIRED = "expired"
    NOT_YET_VALID = "not_yet_valid"
    NONCE = "nonce"
    SUBJECT = "subject"
    EMAIL = "email"
    EMAIL_UNVERIFIED = "email_unverified"
    MFA = "mfa"


class OidcTokenError(Exception):
    """The ID token does not prove the user's identity.

    ``reason`` says which check failed. The message names only that code,
    so the exception can be logged without exposing the token.
    """

    def __init__(self, reason: OidcFailure) -> None:
        super().__init__(f"The ID token was refused ({reason.value}).")
        self.reason = reason


class OidcKeysUnavailableError(Exception):
    """The IdP's signing keys could not be fetched (network failure or a bad JWKS)."""

    def __init__(self) -> None:
        super().__init__("The identity provider's signing keys are unavailable.")


class OidcConfigurationError(Exception):
    """Single sign-on is switched on but cannot be configured safely."""


class SigningKeySource(Protocol):
    """Where the verifier gets the public key that signed a token.

    Production uses :class:`JwksSigningKeySource`; tests inject local keys so
    no network is involved.
    """

    def signing_key_for(self, id_token: str) -> PyJWK:
        """Return the key named by the token's ``kid`` header.

        Raises:
            OidcTokenError: no key matches, or the header cannot be read.
            OidcKeysUnavailableError: the keys cannot be fetched.
        """


def require_secure_url(url: str, *, purpose: str) -> str:
    """Return ``url`` when it is ``https`` (``http`` only for a loopback host).

    Signing keys fetched over plain HTTP could be replaced in transit, which
    would let anyone sign tokens. A local development IdP on ``localhost``
    is the only exception.

    Raises:
        OidcConfigurationError: any other URL.
    """

    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme == "https" and host:
        return url
    if parts.scheme == "http" and _is_loopback(host):
        return url
    raise OidcConfigurationError(f"{purpose} must be an https URL (http only on a loopback host).")


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class JwksSigningKeySource:
    """Signing keys from the IdP's JWKS endpoint, cached and fetched with a deadline.

    The whole JWK set is cached for ``cache_seconds``. A token whose ``kid``
    is not in the cached set triggers one refetch (rate-limited by
    PyJWKClient's cooldown), so key rotation works without a restart.
    ``cache_keys`` stays off: that per-``kid`` cache never expires, so a key
    the IdP has withdrawn would stay trusted for the life of the process.
    """

    def __init__(
        self,
        jwks_url: str,
        *,
        timeout_seconds: float = JWKS_TIMEOUT_SECONDS,
        cache_seconds: float = JWKS_CACHE_SECONDS,
    ) -> None:
        self._client = PyJWKClient(
            require_secure_url(jwks_url, purpose="OIDC_JWKS_URL"),
            cache_keys=False,
            cache_jwk_set=True,
            lifespan=cache_seconds,
            timeout=timeout_seconds,
        )

    def signing_key_for(self, id_token: str) -> PyJWK:
        try:
            return self._client.get_signing_key_from_jwt(id_token)
        except (jwt.PyJWKClientConnectionError, jwt.PyJWKSetError, ValueError):
            # Network failure, a JWKS without usable keys, or a body that is
            # not JSON: the IdP is unavailable, the token is not at fault.
            raise OidcKeysUnavailableError() from None
        except jwt.PyJWKClientError:
            raise OidcTokenError(OidcFailure.SIGNING_KEY) from None
        except jwt.PyJWTError:
            raise OidcTokenError(OidcFailure.MALFORMED) from None


@dataclass(frozen=True, slots=True)
class VerifiedIdentity:
    """The facts a verified ID token establishes about the user."""

    issuer: str
    subject: str
    #: Lower-cased, so it compares like the stored account emails.
    email: str
    expires_at: datetime
    #: SHA-256 of the exact token, so the caller can refuse a replay of it.
    fingerprint: str


@dataclass(frozen=True, slots=True)
class OidcVerifierPolicy:
    """What an acceptable ID token must prove, beyond issuer and audience."""

    allowed_algorithms: frozenset[str] = frozenset({"RS256"})
    require_mfa: bool = True
    mfa_amr_values: frozenset[str] = frozenset({"mfa", "otp", "hwk", "swk", "sms", "totp"})
    clock_skew_seconds: int = 60

    def __post_init__(self) -> None:
        if not self.allowed_algorithms or not self.allowed_algorithms <= ASYMMETRIC_ALGORITHMS:
            raise OidcConfigurationError(
                "OIDC ID tokens must use an asymmetric signature algorithm."
            )
        if self.require_mfa and not self.mfa_amr_values:
            raise OidcConfigurationError("OIDC_REQUIRE_MFA needs at least one OIDC_MFA_AMR_VALUES.")
        if self.clock_skew_seconds < 0:
            raise OidcConfigurationError("OIDC_CLOCK_SKEW_SECONDS cannot be negative.")

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        return cls(
            allowed_algorithms=frozenset(settings.oidc_allowed_algorithms),
            require_mfa=settings.oidc_require_mfa,
            mfa_amr_values=frozenset(settings.oidc_mfa_amr_values),
            clock_skew_seconds=settings.oidc_clock_skew_seconds,
        )


#: PyJWT failures in the order they must be matched (subclasses first).
_DECODE_FAILURES: Final[tuple[tuple[type[jwt.PyJWTError], OidcFailure], ...]] = (
    (jwt.ExpiredSignatureError, OidcFailure.EXPIRED),
    (jwt.ImmatureSignatureError, OidcFailure.NOT_YET_VALID),
    (jwt.InvalidAudienceError, OidcFailure.AUDIENCE),
    (jwt.InvalidIssuerError, OidcFailure.ISSUER),
    (jwt.InvalidAlgorithmError, OidcFailure.ALGORITHM),
    (jwt.InvalidSignatureError, OidcFailure.SIGNATURE),
)


class OidcTokenVerifier:
    """Verify an IdP ID token and return the identity it proves."""

    def __init__(
        self,
        *,
        issuer: str,
        client_id: str,
        key_source: SigningKeySource,
        policy: OidcVerifierPolicy | None = None,
    ) -> None:
        if not issuer or len(issuer) > MAX_IDENTITY_CLAIM_LENGTH or not client_id:
            raise OidcConfigurationError("OIDC sign-in needs OIDC_ISSUER and OIDC_CLIENT_ID.")
        self._issuer = issuer
        self._client_id = client_id
        self._keys = key_source
        self._policy = policy or OidcVerifierPolicy()

    @classmethod
    def from_settings(
        cls, settings: Settings, *, key_source: SigningKeySource | None = None
    ) -> Self:
        """Build the verifier the settings describe (JWKS from ``oidc_jwks_endpoint``).

        Raises:
            OidcConfigurationError: issuer, client id or JWKS URL missing or unsafe.
        """

        issuer = settings.oidc_issuer
        jwks_url = settings.oidc_jwks_endpoint
        if not issuer or not settings.oidc_client_id or not jwks_url:
            raise OidcConfigurationError("OIDC sign-in needs OIDC_ISSUER and OIDC_CLIENT_ID.")
        require_secure_url(issuer, purpose="OIDC_ISSUER")
        return cls(
            issuer=issuer,
            client_id=settings.oidc_client_id,
            key_source=key_source or JwksSigningKeySource(jwks_url),
            policy=OidcVerifierPolicy.from_settings(settings),
        )

    def verify(self, id_token: str, *, nonce: str) -> VerifiedIdentity:
        """Check every rule in the module docstring and return the proven identity.

        Raises:
            OidcTokenError: the token is refused (``reason`` says why).
            OidcKeysUnavailableError: the IdP's keys cannot be fetched.
        """

        if not isinstance(id_token, str) or not 0 < len(id_token) <= MAX_ID_TOKEN_LENGTH:
            raise OidcTokenError(OidcFailure.MALFORMED)
        self._check_header(id_token)
        claims = self._decode(id_token, self._keys.signing_key_for(id_token))
        self._check_authorized_party(claims)
        self._check_nonce(claims, nonce)
        email = self._verified_email(claims)
        self._check_mfa(claims)
        return VerifiedIdentity(
            issuer=self._issuer,
            subject=self._subject(claims),
            email=email,
            expires_at=self._expiry(claims),
            fingerprint=hashlib.sha256(id_token.encode("utf-8")).hexdigest(),
        )

    def _check_header(self, id_token: str) -> None:
        """Refuse a disallowed ``alg`` before any key is fetched for it."""

        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError:
            raise OidcTokenError(OidcFailure.MALFORMED) from None
        algorithm = header.get("alg")
        if not isinstance(algorithm, str) or algorithm not in self._policy.allowed_algorithms:
            raise OidcTokenError(OidcFailure.ALGORITHM)
        if "crit" in header:
            # No JWS extension is understood here, so RFC 7515 4.1.11 requires refusal.
            raise OidcTokenError(OidcFailure.MALFORMED)

    def _decode(self, id_token: str, key: PyJWK) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key=key,
                algorithms=sorted(self._policy.allowed_algorithms),
                audience=self._client_id,
                issuer=self._issuer,
                leeway=self._policy.clock_skew_seconds,
                options={
                    "require": list(_REQUIRED_CLAIMS),
                    "enforce_minimum_key_length": True,
                },
            )
        except jwt.PyJWTError as exc:
            reason = next(
                (code for kind, code in _DECODE_FAILURES if isinstance(exc, kind)),
                OidcFailure.MALFORMED,
            )
            raise OidcTokenError(reason) from None
        except (TypeError, ValueError, OverflowError):
            # PyJWT can raise these on hostile NumericDate values.
            raise OidcTokenError(OidcFailure.MALFORMED) from None
        return claims

    def _check_authorized_party(self, claims: Mapping[str, Any]) -> None:
        audience = claims["aud"]
        audiences = [audience] if isinstance(audience, str) else list(audience)
        party = claims.get("azp")
        if party is None:
            if len(audiences) > 1:
                raise OidcTokenError(OidcFailure.AUTHORIZED_PARTY)
            return
        if party != self._client_id:
            raise OidcTokenError(OidcFailure.AUTHORIZED_PARTY)

    @staticmethod
    def _check_nonce(claims: Mapping[str, Any], nonce: str) -> None:
        claimed = claims.get("nonce")
        if (
            not isinstance(claimed, str)
            or not isinstance(nonce, str)
            or not 0 < len(nonce) <= MAX_NONCE_LENGTH
            or not hmac.compare_digest(claimed.encode("utf-8"), nonce.encode("utf-8"))
        ):
            raise OidcTokenError(OidcFailure.NONCE)

    @staticmethod
    def _verified_email(claims: Mapping[str, Any]) -> str:
        email = claims.get("email")
        if (
            not isinstance(email, str)
            or not 3 <= len(email) <= MAX_IDENTITY_CLAIM_LENGTH
            or "@" not in email
            or email != email.strip()
        ):
            raise OidcTokenError(OidcFailure.EMAIL)
        verified = claims.get("email_verified")
        # Boolean true; some IdPs (Cognito for federated users) send "true".
        # ``is True`` matters: ``1 == True`` must not count as verified.
        if verified is not True and verified != "true":
            raise OidcTokenError(OidcFailure.EMAIL_UNVERIFIED)
        return email.lower()

    def _check_mfa(self, claims: Mapping[str, Any]) -> None:
        if not self._policy.require_mfa:
            return
        methods = claims.get("amr")
        if not isinstance(methods, list) or not any(
            isinstance(method, str) and method in self._policy.mfa_amr_values for method in methods
        ):
            raise OidcTokenError(OidcFailure.MFA)

    @staticmethod
    def _subject(claims: Mapping[str, Any]) -> str:
        subject = claims["sub"]
        if (
            not isinstance(subject, str)
            or not 0 < len(subject) <= MAX_IDENTITY_CLAIM_LENGTH
            or subject != subject.strip()
        ):
            raise OidcTokenError(OidcFailure.SUBJECT)
        return subject

    @staticmethod
    def _expiry(claims: Mapping[str, Any]) -> datetime:
        try:
            return datetime.fromtimestamp(int(claims["exp"]), UTC)
        except (TypeError, ValueError, OverflowError, OSError):
            raise OidcTokenError(OidcFailure.MALFORMED) from None
