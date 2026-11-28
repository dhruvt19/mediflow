"""SEC-007: strict claims, controlled failures, and database-backed RBAC."""

from __future__ import annotations

import json
import random
import secrets
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from unittest.mock import Mock

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import InvalidTokenError
from app.dependencies.auth import get_authenticated_session, get_current_user
from app.dependencies.db import get_db
from app.dependencies.rbac import require_admin
from app.models.enums import UserRole
from app.models.user import User
from app.security.jwt import create_access_token, decode_access_token


def _invalid_cases() -> list:
    cases = [
        pytest.param("missing", claim, None, id=f"missing-{claim}")
        for claim in ("sub", "role", "iat", "exp", "type", "iss", "aud", "jti", "ver")
    ]
    values = {
        "sub": ["", "invalid", 1, True, [], {}, ["value"], {"value": "id"}],
        "role": ["", "unsupported", 1, True, [], {}, ["doctor"], {"value": "doctor"}],
        "iat": ["0", True, 0.5, [], {}, -(10**100), 10**100, float("nan"), float("inf")],
        "exp": ["9999999999", True, 0.5, [], {}, -(10**100), 10**100, float("nan"), float("inf")],
        "type": ["", "refresh", "unsupported", 1, True, [], {}, ["access"], {"value": "access"}],
        "nbf": ["0", True, [], {}, 10**100],
        # AUD-041: a token minted for another issuer/audience, or without a
        # well-formed id and version, is refused.
        "iss": ["", "another-service", 1, [], {}],
        "aud": ["", "another-audience", 1, ["another-audience"], {}],
        "jti": ["", "not-hex", 1, True, [], "0" * 31, "g" * 32],
        "ver": ["0", -1, 0.5, True, [], {}],
    }
    for claim, invalid in values.items():
        for index, value in enumerate([None, *invalid]):
            cases.append(pytest.param("replace", claim, value, id=f"invalid-{claim}-{index}"))
    for kind in ("expired", "future_iat", "future_nbf"):
        cases.append(pytest.param(kind, "", None, id=kind))
    for index, value in enumerate([None, [], ["claims"], True, 1, "claims"]):
        cases.append(pytest.param("structure", "", value, id=f"non-object-{index}"))
    generator = random.Random(607)
    for index in range(12):
        value = generator.choice([[], {}, False, [0, {"nested": []}], {"nested": [True]}])
        claim = generator.choice(["sub", "role", "iat", "exp", "type"])
        cases.append(pytest.param("replace", claim, value, id=f"structured-fuzz-{index}"))
    return cases


INVALID_CASES = _invalid_cases()


@pytest.fixture
def jwt_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        jwt_secret_key=secrets.token_urlsafe(64),
        jwt_algorithm="HS256",
    )


def _claims(user_id: uuid.UUID) -> dict[str, object]:
    now = int(datetime.now(UTC).timestamp())
    return {
        "sub": str(user_id),
        "role": "doctor",
        "type": "access",
        "iat": now,
        "exp": now + 3600,
        "iss": "mediflow-api",
        "aud": "mediflow",
        "jti": uuid.uuid4().hex,
        "ver": 0,
    }


def _signed_invalid(
    settings: Settings, user_id: uuid.UUID, kind: str, claim: str, value: object
) -> str:
    claims = _claims(user_id)
    if kind == "structure":
        return jwt.api_jws.encode(
            json.dumps(value).encode(), settings.jwt_secret_key, algorithm="HS256"
        )
    if kind == "missing":
        claims.pop(claim)
    elif kind == "replace":
        claims[claim] = value
    elif kind == "expired":
        claims["exp"] = int(datetime.now(UTC).timestamp()) - 1
    elif kind == "future_iat":
        claims["iat"] = int(datetime.now(UTC).timestamp()) + 300
    elif kind == "future_nbf":
        claims["nbf"] = int(datetime.now(UTC).timestamp()) + 300
    else:
        raise AssertionError("Unknown deterministic test case")
    if not isinstance(claims.get("iss", ""), str):
        # PyJWT refuses to *encode* a non-string issuer; sign the raw JSON so
        # the decoder's handling of such a forged token is still exercised.
        return jwt.api_jws.encode(
            json.dumps(claims).encode(), settings.jwt_secret_key, algorithm=settings.jwt_algorithm
        )
    return jwt.encode(claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


@pytest.mark.parametrize("kind,claim,value", INVALID_CASES)
def test_decoder_rejects_invalid_signed_claims_without_leaking(
    jwt_settings: Settings, kind: str, claim: str, value: object
) -> None:
    token = _signed_invalid(jwt_settings, uuid.uuid4(), kind, claim, value)
    with pytest.raises(jwt.PyJWTError) as raised:
        decode_access_token(token, settings=jwt_settings)
    safe = token not in str(raised.value) and jwt_settings.jwt_secret_key not in str(raised.value)
    assert safe, "Authentication diagnostics must not expose credentials"
    assert raised.value.__suppress_context__


@pytest.fixture
def auth_boundary(
    monkeypatch: pytest.MonkeyPatch, jwt_settings: Settings
) -> Generator[tuple[TestClient, User, Mock], None, None]:
    user = User(id=uuid.uuid4(), role=UserRole.DOCTOR, is_active=True, token_version=0)
    repository = Mock()
    repository.get_by_id.return_value = user
    monkeypatch.setattr("app.dependencies.auth.UserRepository", lambda db: repository)
    revoked = Mock()
    revoked.is_revoked.return_value = False
    monkeypatch.setattr("app.dependencies.auth.RevokedTokenRepository", lambda db: revoked)
    application = FastAPI()
    register_exception_handlers(application)
    application.dependency_overrides[get_settings] = lambda: jwt_settings
    application.dependency_overrides[get_db] = lambda: Mock(spec=Session)

    @application.get("/protected")
    def protected(current_user: User = Depends(get_current_user)) -> dict[str, str]:
        return {"role": current_user.role.value}

    @application.get("/admin")
    def administrator(current_user: User = Depends(require_admin)) -> dict[str, str]:
        return {"role": current_user.role.value}

    with TestClient(application, raise_server_exceptions=False) as client:
        yield client, user, repository


@pytest.mark.parametrize("kind,claim,value", INVALID_CASES)
def test_invalid_claims_are_generic_http_401_before_repository_access(
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
    caplog: pytest.LogCaptureFixture,
    kind: str,
    claim: str,
    value: object,
) -> None:
    client, user, repository = auth_boundary
    token = _signed_invalid(jwt_settings, user.id, kind, claim, value)
    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    repository.get_by_id.assert_not_called()
    generic = (
        response.json()["error_code"] == "invalid_token"
        and response.json()["message"] == InvalidTokenError().message
    )
    assert generic, "Malformed credentials must use the established generic authentication error"
    safe = all(
        token not in text and jwt_settings.jwt_secret_key not in text
        for text in (response.text, caplog.text)
    )
    assert safe, "HTTP responses and logs must not expose credentials"


def test_valid_issued_access_token_is_typed_immutable_and_accepted(
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
) -> None:
    client, user, repository = auth_boundary
    token = create_access_token(user_id=user.id, role=user.role, settings=jwt_settings)
    validated = decode_access_token(token, settings=jwt_settings)
    assert validated.sub == user.id and validated.role is user.role and validated.type == "access"
    assert validated.iat < validated.exp and validated.iat.tzinfo is UTC
    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    repository.get_by_id.assert_called_once_with(user.id)
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        validated.type = "refresh"


def test_valid_token_keeps_database_role_authoritative(
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
) -> None:
    client, user, _ = auth_boundary
    claims = _claims(user.id)
    claims["role"] = "admin"
    token = jwt.encode(claims, jwt_settings.jwt_secret_key, algorithm="HS256")
    response = client.get("/admin", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json()["error_code"] == "permission_denied"
    user.role = UserRole.ADMIN
    assert client.get("/admin", headers={"Authorization": f"Bearer {token}"}).status_code == 200


@pytest.mark.parametrize("state,expected", [("unknown", 401), ("inactive", 403)])
def test_existing_account_state_semantics_remain(
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
    state: str,
    expected: int,
) -> None:
    client, user, repository = auth_boundary
    token = create_access_token(user_id=user.id, role=user.role, settings=jwt_settings)
    if state == "unknown":
        repository.get_by_id.return_value = None
    else:
        user.is_active = False
    assert (
        client.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code
        == expected
    )


def test_auth_dependency_rejects_refresh_before_user_lookup(
    monkeypatch: pytest.MonkeyPatch,
    jwt_settings: Settings,
) -> None:
    repository_type = Mock()
    monkeypatch.setattr("app.dependencies.auth.UserRepository", repository_type)
    claims = _claims(uuid.uuid4())
    claims["type"] = "refresh"
    token = jwt.encode(claims, jwt_settings.jwt_secret_key, algorithm="HS256")
    with pytest.raises(InvalidTokenError):
        get_authenticated_session(token=token, settings=jwt_settings, db=Mock(spec=Session))
    repository_type.assert_not_called()


def test_a_token_from_before_sessions_were_revoked_is_refused(
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
) -> None:
    """AUD-041: bumping ``token_version`` signs the user out everywhere."""

    client, user, _ = auth_boundary
    token = create_access_token(user_id=user.id, role=user.role, settings=jwt_settings)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/protected", headers=headers).status_code == 200
    user.token_version = 1
    response = client.get("/protected", headers=headers)
    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_token"
    fresh = create_access_token(
        user_id=user.id, role=user.role, settings=jwt_settings, token_version=1
    )
    assert client.get("/protected", headers={"Authorization": f"Bearer {fresh}"}).status_code == 200


def test_a_revoked_token_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    auth_boundary: tuple[TestClient, User, Mock],
    jwt_settings: Settings,
) -> None:
    client, user, _ = auth_boundary
    token = create_access_token(user_id=user.id, role=user.role, settings=jwt_settings)
    revoked_jti = decode_access_token(token, settings=jwt_settings).jti
    revoked = Mock()
    revoked.is_revoked.side_effect = lambda jti: jti == revoked_jti
    monkeypatch.setattr("app.dependencies.auth.RevokedTokenRepository", lambda db: revoked)
    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    other = create_access_token(user_id=user.id, role=user.role, settings=jwt_settings)
    assert client.get("/protected", headers={"Authorization": f"Bearer {other}"}).status_code == 200


def test_issued_tokens_carry_issuer_audience_id_and_version(jwt_settings: Settings) -> None:
    token = create_access_token(
        user_id=uuid.uuid4(), role=UserRole.ADMIN, settings=jwt_settings, token_version=3
    )
    raw = jwt.decode(token, options={"verify_signature": False})
    assert raw["iss"] == jwt_settings.jwt_issuer
    assert raw["aud"] == jwt_settings.jwt_audience
    assert raw["ver"] == 3
    assert len(raw["jti"]) == 32
    other = create_access_token(user_id=uuid.uuid4(), role=UserRole.ADMIN, settings=jwt_settings)
    assert jwt.decode(other, options={"verify_signature": False})["jti"] != raw["jti"]


@pytest.mark.parametrize(
    "token",
    [None, 1, True, {}, [], b"invalid"],
    ids=["null", "integer", "boolean", "object", "list", "bytes"],
)
def test_non_string_token_input_is_controlled(jwt_settings: Settings, token: object) -> None:
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token, settings=jwt_settings)


@pytest.mark.parametrize(
    "token",
    ["not-a-token", "a.b.c", "malformed-" * 2000],
    ids=["malformed", "segments", "oversized-malformed"],
)
def test_extremely_malformed_bearer_input_is_http_401(
    auth_boundary: tuple[TestClient, User, Mock],
    token: str,
) -> None:
    client, _, repository = auth_boundary
    assert client.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    repository.get_by_id.assert_not_called()
