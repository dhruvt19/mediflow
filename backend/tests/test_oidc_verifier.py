"""AUD-038: ID token verification for single sign-on. No database, no network.

Tokens are signed with an RSA key generated here; the verifier gets the public
key through an injected key source instead of the identity provider's JWKS.
"""

from __future__ import annotations

import hashlib
import time
from typing import Any

import jwt
import pytest

from app.core.config import Settings
from app.security.oidc import (
    JwksSigningKeySource,
    OidcConfigurationError,
    OidcFailure,
    OidcKeysUnavailableError,
    OidcTokenError,
    OidcTokenVerifier,
    OidcVerifierPolicy,
    require_secure_url,
)
from tests.oidc_support import (
    CLIENT_ID,
    ISSUER,
    NONCE,
    OMIT,
    SUBJECT,
    IdTokenFactory,
    StaticKeySource,
    generate_rsa_key,
    make_verifier,
    public_jwk,
)

PRIVATE_KEY = generate_rsa_key()
OTHER_KEY = generate_rsa_key()


@pytest.fixture
def tokens() -> IdTokenFactory:
    return IdTokenFactory(PRIVATE_KEY, email="Doctor.One@MediFlow.example.com")


@pytest.fixture
def keys() -> StaticKeySource:
    return StaticKeySource(public_jwk(PRIVATE_KEY))


def _refusal(verifier: OidcTokenVerifier, token: str, *, nonce: str = NONCE) -> OidcFailure:
    with pytest.raises(OidcTokenError) as raised:
        verifier.verify(token, nonce=nonce)
    return raised.value.reason


# --- accepted -------------------------------------------------------------------


def test_a_valid_token_with_mfa_proves_the_identity(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    token = tokens.token()

    identity = make_verifier(keys).verify(token, nonce=NONCE)

    assert identity.issuer == ISSUER
    assert identity.subject == SUBJECT
    assert identity.email == "doctor.one@mediflow.example.com"  # lower-cased for lookup
    assert identity.fingerprint == hashlib.sha256(token.encode()).hexdigest()
    assert abs(identity.expires_at.timestamp() - (time.time() + 300)) < 30


def test_a_token_within_the_clock_skew_is_accepted(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    now = int(time.time())
    token = tokens.token(exp=now - 30, iat=now - 330, nbf=now + 30)

    assert make_verifier(keys).verify(token, nonce=NONCE).subject == SUBJECT


def test_several_audiences_are_accepted_when_azp_names_this_client(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    token = tokens.token(aud=[CLIENT_ID, "another-api"], azp=CLIENT_ID)

    assert make_verifier(keys).verify(token, nonce=NONCE).subject == SUBJECT


def test_email_verified_as_the_string_true_is_accepted(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    assert make_verifier(keys).verify(tokens.token(email_verified="true"), nonce=NONCE)


def test_without_required_mfa_a_token_without_amr_is_accepted(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    verifier = make_verifier(keys, policy=OidcVerifierPolicy(require_mfa=False))

    assert verifier.verify(tokens.token(amr=OMIT), nonce=NONCE).subject == SUBJECT


# --- refused: MFA, issuer, audience, time, nonce, email ------------------------


@pytest.mark.parametrize("amr", [OMIT, [], ["pwd"], "mfa", [["mfa"]]])
def test_mfa_is_required_by_default(
    tokens: IdTokenFactory, keys: StaticKeySource, amr: Any
) -> None:
    assert _refusal(make_verifier(keys), tokens.token(amr=amr)) is OidcFailure.MFA


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"iss": "https://evil.example/realms/mediflow"}, OidcFailure.ISSUER),
        ({"iss": ISSUER + "/"}, OidcFailure.ISSUER),
        ({"aud": "some-other-client"}, OidcFailure.AUDIENCE),
        ({"aud": [CLIENT_ID, "another-api"]}, OidcFailure.AUTHORIZED_PARTY),
        ({"azp": "some-other-client"}, OidcFailure.AUTHORIZED_PARTY),
        ({"exp": int(time.time()) - 3600}, OidcFailure.EXPIRED),
        ({"nbf": int(time.time()) + 3600}, OidcFailure.NOT_YET_VALID),
        ({"iat": int(time.time()) + 3600}, OidcFailure.NOT_YET_VALID),
        ({"nonce": "a-different-nonce-from-another-flow-000000"}, OidcFailure.NONCE),
        ({"nonce": OMIT}, OidcFailure.NONCE),
        ({"email": OMIT}, OidcFailure.EMAIL),
        ({"email": "not-an-address"}, OidcFailure.EMAIL),
        ({"email_verified": False}, OidcFailure.EMAIL_UNVERIFIED),
        ({"email_verified": OMIT}, OidcFailure.EMAIL_UNVERIFIED),
        ({"email_verified": 1}, OidcFailure.EMAIL_UNVERIFIED),
        ({"email_verified": "yes"}, OidcFailure.EMAIL_UNVERIFIED),
        ({"sub": OMIT}, OidcFailure.MALFORMED),
        ({"sub": "x" * 256}, OidcFailure.SUBJECT),
        ({"exp": OMIT}, OidcFailure.MALFORMED),
        ({"iat": OMIT}, OidcFailure.MALFORMED),
    ],
)
def test_claims_that_do_not_prove_the_identity_are_refused(
    tokens: IdTokenFactory,
    keys: StaticKeySource,
    claims: dict[str, Any],
    reason: OidcFailure,
) -> None:
    assert _refusal(make_verifier(keys), tokens.token(**claims)) is reason


def test_the_nonce_must_be_the_one_the_bff_sent(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    token = tokens.token()

    for nonce in ("another-flow-nonce-0000000000000000000000", "", "x" * 600):
        assert _refusal(make_verifier(keys), token, nonce=nonce) is OidcFailure.NONCE


# --- refused: algorithms and signatures -----------------------------------------


def test_alg_none_is_refused_before_any_key_lookup(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    assert _refusal(make_verifier(keys), tokens.unsigned()) is OidcFailure.ALGORITHM
    assert keys.lookups == 0


def test_hs256_is_refused_before_any_key_lookup(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    shared_secret = "a-shared-secret-that-anyone-with-the-client-secret-has"
    hs256 = tokens.sign(tokens.claims(), algorithm="HS256", key=shared_secret)

    assert _refusal(make_verifier(keys), hs256) is OidcFailure.ALGORITHM
    assert _refusal(make_verifier(keys), tokens.hmac_with_public_key()) is OidcFailure.ALGORITHM
    assert keys.lookups == 0


def test_an_allowed_algorithm_must_match_the_key(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    verifier = make_verifier(
        keys, policy=OidcVerifierPolicy(allowed_algorithms=frozenset({"RS256", "RS384"}))
    )
    rs384 = tokens.sign(tokens.claims(), algorithm="RS384")

    assert _refusal(verifier, rs384) is OidcFailure.ALGORITHM  # the JWK is bound to RS256


def test_a_token_signed_by_another_key_is_refused(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    forged = tokens.sign(tokens.claims(), key=OTHER_KEY)

    assert _refusal(make_verifier(keys), forged) is OidcFailure.SIGNATURE


def test_a_tampered_payload_is_refused(tokens: IdTokenFactory, keys: StaticKeySource) -> None:
    header, _payload, signature = tokens.token().split(".")
    _, other_payload, _ = tokens.token(email="attacker@mediflow.example.com").split(".")

    tampered = f"{header}.{other_payload}.{signature}"

    assert _refusal(make_verifier(keys), tampered) is OidcFailure.SIGNATURE


def test_an_unknown_key_id_is_refused(tokens: IdTokenFactory, keys: StaticKeySource) -> None:
    unknown = tokens.sign(tokens.claims(), headers={"kid": "not-a-published-key"})

    assert _refusal(make_verifier(keys), unknown) is OidcFailure.SIGNING_KEY


def test_a_critical_header_extension_is_refused(
    tokens: IdTokenFactory, keys: StaticKeySource
) -> None:
    token = tokens.sign(tokens.claims(), headers={"crit": ["exp"]})

    assert _refusal(make_verifier(keys), token) is OidcFailure.MALFORMED


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c", "x" * 20_000])
def test_garbage_is_refused_as_malformed(keys: StaticKeySource, token: str) -> None:
    assert _refusal(make_verifier(keys), token) is OidcFailure.MALFORMED


@pytest.mark.parametrize("claims", [{"amr": ["pwd"]}, {"exp": int(time.time()) - 3600}])
def test_refusals_never_carry_token_content(
    tokens: IdTokenFactory, keys: StaticKeySource, claims: dict[str, Any]
) -> None:
    token = tokens.token(**claims)

    with pytest.raises(OidcTokenError) as raised:
        make_verifier(keys).verify(token, nonce=NONCE)

    error = raised.value
    text = f"{error!s} {error!r}"
    for secret in (token, NONCE, SUBJECT, "doctor.one", "Doctor.One"):
        assert secret not in text
    # No chained PyJWT exception (whose message could quote claims) is shown.
    assert error.__cause__ is None
    assert error.__context__ is None or error.__suppress_context__


# --- configuration ----------------------------------------------------------------


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, app_env="test", **values)


@pytest.mark.parametrize(
    "algorithms", [frozenset(), frozenset({"HS256"}), frozenset({"RS256", "none"})]
)
def test_only_asymmetric_algorithms_can_be_configured(algorithms: frozenset[str]) -> None:
    with pytest.raises(OidcConfigurationError):
        OidcVerifierPolicy(allowed_algorithms=algorithms)


def test_mfa_cannot_be_required_without_accepted_methods() -> None:
    with pytest.raises(OidcConfigurationError):
        OidcVerifierPolicy(require_mfa=True, mfa_amr_values=frozenset())


def test_the_verifier_follows_the_settings(tokens: IdTokenFactory, keys: StaticKeySource) -> None:
    settings = _settings(
        oidc_enabled=True,
        oidc_issuer=ISSUER,
        oidc_client_id=CLIENT_ID,
        oidc_require_mfa=False,
        oidc_clock_skew_seconds=0,
    )
    verifier = OidcTokenVerifier.from_settings(settings, key_source=keys)

    assert verifier.verify(tokens.token(amr=OMIT), nonce=NONCE).subject == SUBJECT
    now = int(time.time())
    assert _refusal(verifier, tokens.token(exp=now - 5, iat=now - 60)) is OidcFailure.EXPIRED


def test_the_verifier_needs_an_issuer_and_a_client_id() -> None:
    with pytest.raises(OidcConfigurationError):
        OidcTokenVerifier.from_settings(_settings())


def test_the_jwks_endpoint_defaults_to_the_issuer_layout() -> None:
    settings = _settings(oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID)

    assert settings.oidc_jwks_endpoint == ISSUER + "/.well-known/jwks.json"
    # Building the production key source fetches nothing until a token arrives.
    assert isinstance(OidcTokenVerifier.from_settings(settings), OidcTokenVerifier)


@pytest.mark.parametrize(
    "url",
    [
        "http://idp.example.com/jwks.json",
        "ftp://idp.example.com/jwks.json",
        "https:///jwks.json",
        "file:///etc/jwks.json",
    ],
)
def test_signing_keys_are_only_fetched_over_https(url: str) -> None:
    with pytest.raises(OidcConfigurationError):
        JwksSigningKeySource(url)
    with pytest.raises(OidcConfigurationError):
        OidcTokenVerifier.from_settings(
            _settings(oidc_issuer=ISSUER, oidc_client_id=CLIENT_ID, oidc_jwks_url=url)
        )


@pytest.mark.parametrize(
    "url", ["http://localhost:8080/jwks", "http://127.0.0.1/jwks", "http://[::1]:9000/jwks"]
)
def test_plain_http_is_allowed_only_for_a_loopback_development_idp(url: str) -> None:
    assert require_secure_url(url, purpose="test") == url


# --- the JWKS key source ------------------------------------------------------------


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (jwt.PyJWKClientConnectionError("connection refused"), OidcKeysUnavailableError),
        (jwt.PyJWKSetError("no usable keys"), OidcKeysUnavailableError),
        (ValueError("not JSON"), OidcKeysUnavailableError),
        (jwt.PyJWKClientError("no matching kid"), OidcTokenError),
        (jwt.DecodeError("bad header"), OidcTokenError),
    ],
)
def test_jwks_failures_are_classified(
    monkeypatch: pytest.MonkeyPatch, failure: Exception, expected: type[Exception]
) -> None:
    source = JwksSigningKeySource("https://idp.test.example/jwks.json")

    def fail(_token: str) -> None:
        raise failure

    monkeypatch.setattr(source._client, "get_signing_key_from_jwt", fail)

    with pytest.raises(expected) as raised:
        source.signing_key_for("header.payload.signature")
    assert "connection refused" not in str(raised.value)


def test_jwks_source_returns_the_matching_key(monkeypatch: pytest.MonkeyPatch) -> None:
    source = JwksSigningKeySource("https://idp.test.example/jwks.json")
    key = public_jwk(PRIVATE_KEY)
    monkeypatch.setattr(source._client, "get_signing_key_from_jwt", lambda _token: key)

    assert source.signing_key_for("header.payload.signature") is key
