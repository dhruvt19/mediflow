"""AUD-038: single sign-on through ``POST /api/v1/auth/oidc/exchange``.

ID tokens are signed with an RSA key generated here and verified through an
injected key source, so no test reaches a network or a real identity provider.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.dependencies.auth import get_oidc_token_verifier
from app.main import app
from app.models.audit_event import AuditEvent
from app.models.enums import AuditAction, AuditOutcome
from app.models.user import User
from app.security.jwt import decode_access_token
from app.security.oidc import OidcKeysUnavailableError, OidcTokenVerifier
from app.services.auth_service import SSO_REFUSED_MESSAGE
from tests.conftest import TEST_PASSWORD, settings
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

EXCHANGE = "/api/v1/auth/oidc/exchange"
ME = "/api/v1/users/me"
PRIVATE_KEY = generate_rsa_key()

SSO_SETTINGS = settings.model_copy(
    update={"oidc_enabled": True, "oidc_issuer": ISSUER, "oidc_client_id": CLIENT_ID}
)


def _keys() -> StaticKeySource:
    return StaticKeySource(public_jwk(PRIVATE_KEY))


def _use(settings_value: Settings, verifier: OidcTokenVerifier | None = None) -> None:
    app.dependency_overrides[get_settings] = lambda: settings_value
    if verifier is not None:
        app.dependency_overrides[get_oidc_token_verifier] = lambda: verifier


@pytest.fixture
def sso(client: TestClient) -> Generator[TestClient, None, None]:
    """``client`` with SSO switched on and the local key source injected.

    The ``client`` fixture clears every dependency override at teardown.
    """

    _use(SSO_SETTINGS, make_verifier(_keys()))
    yield client


@pytest.fixture
def tokens_for() -> Callable[[User], IdTokenFactory]:
    def factory(user: User) -> IdTokenFactory:
        return IdTokenFactory(PRIVATE_KEY, email=user.email)

    return factory


def _exchange(client: TestClient, id_token: str, nonce: str = NONCE) -> Any:
    return client.post(EXCHANGE, json={"id_token": id_token, "nonce": nonce})


def _audit_events(db_session: Session, user: User, action: AuditAction) -> list[AuditEvent]:
    return list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.entity_id == user.id, AuditEvent.action == action.value
            )
        )
    )


def _assert_refused(response: Any, id_token: str) -> None:
    assert response.status_code == 401
    body = response.json()
    assert body["error_code"] == "invalid_credentials"
    assert body["message"] == SSO_REFUSED_MESSAGE
    # The error never echoes the token or anything inside it.
    assert id_token not in response.text and NONCE not in response.text
    assert SUBJECT not in response.text and "@" not in response.text


# --- success ------------------------------------------------------------------------


def test_a_valid_token_with_mfa_signs_the_user_in(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    response = _exchange(sso, tokens_for(doctor_user).token())

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    # The same session token as password login: claims, issuer, audience, version.
    claims = decode_access_token(body["access_token"], settings=settings)
    assert claims.sub == doctor_user.id
    assert claims.role == doctor_user.role
    assert claims.ver == doctor_user.token_version
    me = sso.get(ME, headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == doctor_user.email


def test_sign_in_is_audited_with_the_auth_method(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    assert _exchange(sso, tokens_for(doctor_user).token()).status_code == 200
    assert _exchange(sso, tokens_for(doctor_user).token(iat=OMIT)).status_code == 401

    events = _audit_events(db_session, doctor_user, AuditAction.AUTH_SIGNED_IN)
    assert len(events) == 1
    event = events[0]
    assert event.actor_id == doctor_user.id
    assert event.entity_type == "user"
    assert event.outcome is AuditOutcome.SUCCESS
    assert event.event_metadata == {
        "auth_method": "oidc",
        "fields_updated": ["oidc_issuer", "oidc_subject"],
    }


def test_the_first_sign_in_links_and_later_ones_resolve_by_subject(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    assert _exchange(sso, tokens_for(doctor_user).token()).status_code == 200
    db_session.refresh(doctor_user)
    assert (doctor_user.oidc_issuer, doctor_user.oidc_subject) == (ISSUER, SUBJECT)

    # The address changed at the identity provider; the link still finds the user.
    renamed = IdTokenFactory(PRIVATE_KEY, email="renamed.doctor@mediflow.example.com")
    response = _exchange(sso, renamed.token())

    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    assert decode_access_token(token, settings=settings).sub == doctor_user.id
    later = _audit_events(db_session, doctor_user, AuditAction.AUTH_SIGNED_IN)[-1]
    assert later.event_metadata == {"auth_method": "oidc", "fields_updated": []}


def test_the_email_is_matched_ignoring_case(
    sso: TestClient, db_session: Session, doctor_user: User
) -> None:
    shouting = IdTokenFactory(PRIVATE_KEY, email=doctor_user.email.upper())

    assert _exchange(sso, shouting.token()).status_code == 200
    db_session.refresh(doctor_user)
    assert doctor_user.oidc_subject == SUBJECT


# --- refused tokens -------------------------------------------------------------------


def test_a_token_without_amr_is_refused_when_mfa_is_required(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    token = tokens_for(doctor_user).token(amr=OMIT)

    _assert_refused(_exchange(sso, token), token)
    db_session.refresh(doctor_user)
    assert doctor_user.oidc_subject is None
    assert _audit_events(db_session, doctor_user, AuditAction.AUTH_SIGNED_IN) == []


@pytest.mark.parametrize(
    "forge",
    [
        pytest.param(lambda tokens: tokens.token(iss="https://evil.example/realm"), id="wrong-iss"),
        pytest.param(lambda tokens: tokens.token(aud="another-client"), id="wrong-aud"),
        pytest.param(
            lambda tokens: tokens.token(
                exp=int(datetime.now(UTC).timestamp()) - 3600,
                iat=int(datetime.now(UTC).timestamp()) - 7200,
            ),
            id="expired",
        ),
        pytest.param(lambda tokens: tokens.token(nonce="another-flow-nonce-000000"), id="nonce"),
        pytest.param(lambda tokens: tokens.unsigned(), id="alg-none"),
        pytest.param(
            lambda tokens: tokens.sign(
                tokens.claims(), algorithm="HS256", key="a-shared-secret-of-sufficient-length-1"
            ),
            id="hs256",
        ),
        pytest.param(lambda tokens: tokens.hmac_with_public_key(), id="hs256-public-key"),
        pytest.param(
            lambda tokens: tokens.sign(tokens.claims(), key=generate_rsa_key()), id="other-key"
        ),
    ],
)
def test_tokens_that_do_not_prove_the_identity_are_refused(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
    forge: Callable[[IdTokenFactory], str],
) -> None:
    token = forge(tokens_for(doctor_user))

    _assert_refused(_exchange(sso, token), token)
    db_session.refresh(doctor_user)
    assert doctor_user.oidc_subject is None


def test_a_replayed_token_is_refused(
    sso: TestClient, doctor_user: User, tokens_for: Callable[[User], IdTokenFactory]
) -> None:
    token = tokens_for(doctor_user).token()

    assert _exchange(sso, token).status_code == 200
    _assert_refused(_exchange(sso, token), token)


def test_an_invalid_body_never_echoes_the_token(sso: TestClient) -> None:
    oversized = "eyJ" + "A" * 20_000
    response = sso.post(EXCHANGE, json={"id_token": oversized, "nonce": NONCE})

    assert response.status_code == 422
    assert "AAAAAAAAAA" not in response.text


def test_unavailable_signing_keys_answer_503(sso: TestClient, doctor_user: User) -> None:
    class Unreachable:
        def signing_key_for(self, id_token: str) -> Any:
            raise OidcKeysUnavailableError()

    _use(SSO_SETTINGS, make_verifier(Unreachable()))
    token = IdTokenFactory(PRIVATE_KEY, email=doctor_user.email).token()

    response = _exchange(sso, token)

    assert response.status_code == 503
    assert response.json()["error_code"] == "sso_unavailable"


# --- refused accounts ------------------------------------------------------------------


def test_an_unknown_email_is_refused_and_no_user_is_created(
    sso: TestClient, db_session: Session
) -> None:
    users_before = db_session.scalar(select(func.count()).select_from(User))
    stranger = IdTokenFactory(PRIVATE_KEY, email="nobody.here@mediflow.example.com")
    token = stranger.token()

    _assert_refused(_exchange(sso, token), token)
    assert db_session.scalar(select(func.count()).select_from(User)) == users_before
    assert (
        db_session.scalar(
            select(func.count()).select_from(User).where(User.oidc_subject == SUBJECT)
        )
        == 0
    )


def test_an_inactive_user_is_refused_like_password_login(
    sso: TestClient,
    db_session: Session,
    inactive_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    password = sso.post(
        "/api/v1/auth/login", data={"username": inactive_user.email, "password": TEST_PASSWORD}
    )

    response = _exchange(sso, tokens_for(inactive_user).token())

    assert (
        (response.status_code, response.json()["error_code"])
        == (
            password.status_code,
            password.json()["error_code"],
        )
        == (403, "inactive_user")
    )
    db_session.refresh(inactive_user)
    assert inactive_user.oidc_subject is None  # only active accounts are linked
    refused = _audit_events(db_session, inactive_user, AuditAction.AUTH_SIGN_IN_REFUSED)
    assert [event.event_metadata for event in refused] == [
        {"auth_method": "oidc", "error_code": "inactive_user"}
    ]
    assert refused[0].outcome is AuditOutcome.FAILURE


def test_a_linked_user_deactivated_later_is_refused(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    assert _exchange(sso, tokens_for(doctor_user).token()).status_code == 200
    doctor_user.is_active = False
    db_session.commit()

    response = _exchange(sso, tokens_for(doctor_user).token())

    assert (response.status_code, response.json()["error_code"]) == (403, "inactive_user")


def test_a_locked_user_is_refused_like_password_login(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    doctor_user.locked_until = datetime.now(UTC) + timedelta(minutes=10)
    db_session.commit()
    password = sso.post(
        "/api/v1/auth/login", data={"username": doctor_user.email, "password": TEST_PASSWORD}
    )
    token = tokens_for(doctor_user).token()

    response = _exchange(sso, token)

    _assert_refused(response, token)
    assert (password.status_code, password.json()["error_code"]) == (401, "invalid_credentials")
    refused = _audit_events(db_session, doctor_user, AuditAction.AUTH_SIGN_IN_REFUSED)
    assert [event.event_metadata for event in refused] == [
        {"auth_method": "oidc", "error_code": "account_locked"}
    ]


def test_an_account_linked_to_another_idp_account_is_not_relinked(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    doctor_user.oidc_issuer = ISSUER
    doctor_user.oidc_subject = "the-original-idp-account"
    db_session.commit()
    token = tokens_for(doctor_user).token()  # same email, different subject

    _assert_refused(_exchange(sso, token), token)
    db_session.refresh(doctor_user)
    assert doctor_user.oidc_subject == "the-original-idp-account"


def test_mfa_can_be_delegated_to_an_enforcing_pool(
    client: TestClient, doctor_user: User, tokens_for: Callable[[User], IdTokenFactory]
) -> None:
    relaxed = SSO_SETTINGS.model_copy(update={"oidc_require_mfa": False})
    _use(relaxed, OidcTokenVerifier.from_settings(relaxed, key_source=_keys()))

    assert _exchange(client, tokens_for(doctor_user).token(amr=OMIT)).status_code == 200


# --- switched off -------------------------------------------------------------------------


@pytest.mark.parametrize("body", [{}, {"id_token": "x", "nonce": "y"}])
def test_the_endpoint_is_404_while_sso_is_disabled(
    client: TestClient, db_session: Session, doctor_user: User, body: dict[str, str]
) -> None:
    _use(settings.model_copy(update={"oidc_enabled": False}))
    users_before = db_session.scalar(select(func.count()).select_from(User))

    response = client.post(EXCHANGE, json=body)

    assert response.status_code == 404
    assert response.json() == client.post("/api/v1/auth/no-such-route", json=body).json() | {
        "correlation_id": response.json()["correlation_id"]
    }
    assert db_session.scalar(select(func.count()).select_from(User)) == users_before


def test_the_session_token_carries_the_current_token_version(
    sso: TestClient,
    db_session: Session,
    doctor_user: User,
    tokens_for: Callable[[User], IdTokenFactory],
) -> None:
    doctor_user.token_version = 3
    db_session.commit()

    token = _exchange(sso, tokens_for(doctor_user).token()).json()["access_token"]

    assert jwt.decode(token, options={"verify_signature": False})["ver"] == 3
