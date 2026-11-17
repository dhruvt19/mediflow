"""MF-43: bcrypt 72-byte boundary policy for every password entry point.

These tests need no database. Repositories are replaced with mocks so that the
real schema, service, hashing, endpoint, and error-handling code run together.
Run them with ``--noconftest`` to avoid the legacy schema lifecycle fixture.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from unittest.mock import MagicMock, Mock

import bcrypt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import provision_admin
from app.api.v1.endpoints.auth import router
from app.core.exceptions import register_exception_handlers
from app.core.middleware import correlation_id_middleware
from app.dependencies.services import get_auth_service
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.user import UserCreate
from app.security.password import (
    PASSWORD_MAX_BYTES,
    PasswordPolicyError,
    encode_password,
    hash_password,
    verify_password,
)
from app.services.auth_service import AuthService

PREFIX_72 = "Synthetic-prefix-" + "p" * 55
assert len(PREFIX_72.encode("utf-8")) == PASSWORD_MAX_BYTES

# (label, password, UTF-8 byte length). Character counts differ from byte counts.
WITHIN_LIMIT = [
    ("ascii-71-bytes", "a" * 71, 71),
    ("ascii-72-bytes", "a" * 72, 72),
    ("two-byte-36-chars", "\u00e9" * 36, 72),
    ("three-byte-24-chars", "\u20ac" * 24, 72),
    ("four-byte-18-chars", "\U0001f600" * 18, 72),
    ("mixed-71-bytes", "\U0001f600" * 17 + "abc", 71),
    ("cjk-8-chars-minimum", "\u75c5" * 8, 24),
]
OVER_LIMIT = [
    ("ascii-73-bytes", "a" * 73, 73),
    ("ascii-128-chars-old-max", "a" * 128, 128),
    ("two-byte-37-chars", "\u00e9" * 37, 74),
    ("three-byte-25-chars", "\u20ac" * 25, 75),
    ("four-byte-19-chars", "\U0001f600" * 19, 76),
    ("mixed-73-bytes", "\U0001f600" * 17 + "abcde", 73),
    ("char-straddles-boundary", "a" * 70 + "\u20ac", 73),
]


def _legacy_hash(password_bytes: bytes) -> str:
    """Create a hash the way the pre-MF-43 code stored it (no byte check)."""
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt(rounds=4)).decode("utf-8")


# --- Shared policy: encode, hash, verify -------------------------------------


@pytest.mark.parametrize(("label", "password", "byte_length"), WITHIN_LIMIT)
def test_passwords_within_byte_limit_hash_and_verify_exactly(
    label: str, password: str, byte_length: int
) -> None:
    assert len(password.encode("utf-8")) == byte_length, label
    assert encode_password(password) == password.encode("utf-8")
    stored = hash_password(password)
    assert verify_password(password, stored)
    assert not verify_password(password[:-1], stored)
    assert not verify_password(password + "x", stored)


@pytest.mark.parametrize(("label", "password", "byte_length"), OVER_LIMIT)
def test_passwords_over_byte_limit_are_rejected_not_truncated(
    label: str, password: str, byte_length: int
) -> None:
    assert len(password.encode("utf-8")) == byte_length, label
    with pytest.raises(PasswordPolicyError) as excinfo:
        hash_password(password)
    assert password not in str(excinfo.value)
    assert not verify_password(password, hash_password(password[:8]))


def test_new_hash_policy_is_bcrypt_2b_cost_12_with_unique_salt() -> None:
    password = "Synthetic-new-hash-1"
    first, second = hash_password(password), hash_password(password)
    assert first.startswith("$2b$12$") and len(first) == 60
    assert first != second
    assert verify_password(password, first) and verify_password(password, second)


def test_correct_and_incorrect_passwords() -> None:
    stored = hash_password("Correct-Horse-Battery-1")
    assert verify_password("Correct-Horse-Battery-1", stored)
    assert not verify_password("correct-horse-battery-1", stored)
    assert not verify_password("Correct-Horse-Battery-2", stored)
    assert not verify_password("", stored)


def test_unencodable_password_is_rejected_without_chaining_the_secret() -> None:
    password = "Synthetic\ud800-lone-surrogate"
    with pytest.raises(PasswordPolicyError) as excinfo:
        hash_password(password)
    assert excinfo.value.__context__ is None and excinfo.value.__cause__ is None
    assert password not in str(excinfo.value)
    assert not verify_password(password, hash_password("Synthetic-valid-1"))


# --- Different suffixes after one 72-byte prefix -----------------------------


def test_new_policy_never_hashes_a_password_beyond_the_shared_prefix() -> None:
    assert verify_password(PREFIX_72, hash_password(PREFIX_72))
    for suffix in ("-suffix-one", "-suffix-two", "\u00e9"):
        with pytest.raises(PasswordPolicyError):
            hash_password(PREFIX_72 + suffix)


def test_suffix_variants_never_verify_against_a_legacy_long_password_hash() -> None:
    legacy = _legacy_hash((PREFIX_72 + "-suffix-one").encode("utf-8"))
    assert not verify_password(PREFIX_72 + "-suffix-one", legacy)
    assert not verify_password(PREFIX_72 + "-suffix-two", legacy)
    assert not verify_password(PREFIX_72 + "\u00e9", legacy)


# --- Existing (legacy) hashes ------------------------------------------------


@pytest.mark.parametrize("password", ["StrongPassw0rd!", "a" * 72, "\u00e9" * 36])
@pytest.mark.parametrize("variant", ["$2b$", "$2a$", "$2y$"])
def test_existing_hashes_within_limit_remain_verifiable(password: str, variant: str) -> None:
    stored = variant + _legacy_hash(password.encode("utf-8"))[4:]
    assert verify_password(password, stored)
    assert not verify_password(password + "!", stored)


def test_legacy_long_password_hash_matches_only_its_exact_72_byte_prefix() -> None:
    """Compatibility contract: bcrypt stored only the first 72 bytes.

    The full legacy password is rejected (the stored hash cannot confirm its
    tail). When byte 72 ends on a character boundary, the 72-byte prefix is
    valid text and is the entire secret bcrypt recorded, so it still verifies.
    No other value verifies. No rehash happens in either case. See the next
    test for a boundary that splits a character.
    """
    legacy = _legacy_hash((PREFIX_72 + "-original-tail").encode("utf-8"))
    assert verify_password(PREFIX_72, legacy)
    assert not verify_password(PREFIX_72[:-1], legacy)
    assert not verify_password(PREFIX_72 + "-original-tail", legacy)


def test_legacy_hash_whose_boundary_splits_a_character_matches_no_text_password() -> None:
    """Compatibility contract when byte 72 falls inside a multibyte character.

    ``"a" * 70 + "\u20ac"`` encodes the euro sign as E2 82 AC at bytes 71-73.
    bcrypt recorded bytes 1-72, which end with the incomplete sequence E2 82.
    Those bytes are not valid UTF-8, so no text password encodes to them, and
    over-limit candidates are rejected. The account cannot log in with any
    password and needs an operator reset.
    """
    legacy_password = "a" * 70 + "\u20ac" + "-original-tail"
    recorded = legacy_password.encode("utf-8")[:PASSWORD_MAX_BYTES]
    legacy = _legacy_hash(legacy_password.encode("utf-8"))
    assert bcrypt.checkpw(recorded, legacy.encode("utf-8"))
    with pytest.raises(UnicodeDecodeError):
        recorded.decode("utf-8")
    for candidate in (
        legacy_password,
        "a" * 70 + "\u20ac",
        "a" * 70,
        "a" * 71,
        "a" * 72,
        recorded.decode("utf-8", errors="replace")[:PASSWORD_MAX_BYTES],
        recorded.decode("utf-8", errors="ignore"),
    ):
        assert not verify_password(candidate, legacy)


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "not-a-hash",
        "$2b$12$short",
        "$2b$99$" + "a" * 53,
        "$1$abc$md5crypt",
        "\u00e9" * 60,
        "$2b$12$" + "\u00e9" * 53,
    ],
)
def test_malformed_hashes_fail_closed_without_raising(stored: str) -> None:
    assert verify_password("StrongPassw0rd!", stored) is False


# --- Schema ------------------------------------------------------------------


def _user_payload(password: str) -> dict[str, str]:
    return {
        "email": "synthetic@example.com",
        "password": password,
        "full_name": "Synthetic",
        "role": "doctor",
    }


@pytest.mark.parametrize(("label", "password", "byte_length"), WITHIN_LIMIT)
def test_schema_accepts_passwords_within_limit(label: str, password: str, byte_length: int) -> None:
    assert UserCreate.model_validate(_user_payload(password)).password == password


@pytest.mark.parametrize(("label", "password", "byte_length"), OVER_LIMIT)
def test_schema_rejects_passwords_over_limit_without_echoing_them(
    label: str, password: str, byte_length: int
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        UserCreate.model_validate(_user_payload(password))
    (error,) = excinfo.value.errors()
    assert error["loc"] == ("password",) and error["type"] == "password_policy"
    assert password not in str(excinfo.value)


def test_schema_minimum_counts_characters_not_bytes() -> None:
    with pytest.raises(ValidationError):
        UserCreate.model_validate(_user_payload("\U0001f600" * 7))
    assert UserCreate.model_validate(_user_payload("\U0001f600" * 8))


# --- HTTP registration and login ---------------------------------------------


@pytest.fixture
def auth_boundary(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Mock]:
    repository = Mock()

    def create_user(**fields):
        return User(id=uuid.uuid4(), is_active=True, created_at=datetime.now(UTC), **fields)

    repository.create.side_effect = create_user
    repository.get_by_email.return_value = None
    monkeypatch.setattr("app.services.auth_service.UserRepository", lambda session: repository)
    service = AuthService(Mock())
    app = FastAPI()
    register_exception_handlers(app)
    app.middleware("http")(correlation_id_middleware)
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_auth_service] = lambda: service
    return TestClient(app, raise_server_exceptions=False), repository


@pytest.mark.parametrize("password", ["a" * 72, "\u00e9" * 36, "\U0001f600" * 18])
def test_registration_accepts_limit_and_stores_a_verifiable_hash(
    auth_boundary: tuple[TestClient, Mock], password: str
) -> None:
    client, repository = auth_boundary
    response = client.post("/api/v1/auth/register", json=_user_payload(password))
    assert response.status_code == 201
    stored = repository.create.call_args.kwargs["password_hash"]
    assert verify_password(password, stored) and password not in response.text


@pytest.mark.parametrize("password", ["a" * 73, "\u00e9" * 37, PREFIX_72 + "-suffix"])
def test_registration_rejects_over_limit_before_persistence(
    auth_boundary: tuple[TestClient, Mock], password: str, caplog: pytest.LogCaptureFixture
) -> None:
    client, repository = auth_boundary
    response = client.post("/api/v1/auth/register", json=_user_payload(password))
    assert response.status_code == 422
    (detail,) = (d for d in response.json()["details"] if d["loc"][-1] == "password")
    assert detail["type"] == "password_policy" and "input" not in detail
    assert password not in response.text + caplog.text
    repository.create.assert_not_called()


def _stored_user(password_hash: str) -> User:
    return User(
        id=uuid.uuid4(),
        email="synthetic.doctor@example.com",
        password_hash=password_hash,
        full_name="Synthetic Doctor",
        role=UserRole.DOCTOR,
        is_active=True,
        created_at=datetime.now(UTC),
    )


def _login(client: TestClient, password: str):
    return client.post(
        "/api/v1/auth/login",
        data={"username": "synthetic.doctor@example.com", "password": password},
    )


@pytest.mark.parametrize("password", ["a" * 72, "\u00e9" * 36])
def test_login_accepts_correct_password_at_limit(
    auth_boundary: tuple[TestClient, Mock], password: str
) -> None:
    client, repository = auth_boundary
    repository.get_by_email.return_value = _stored_user(hash_password(password))
    response = _login(client, password)
    assert response.status_code == 200 and response.json()["token_type"] == "bearer"
    wrong = _login(client, password[:-1] + "b")
    assert wrong.status_code == 401 and wrong.json()["error_code"] == "invalid_credentials"


@pytest.mark.parametrize(
    "password", [PREFIX_72 + "-original-tail", PREFIX_72 + "-other-tail", "\u00e9" * 37]
)
def test_login_rejects_over_limit_with_the_invalid_credentials_contract(
    auth_boundary: tuple[TestClient, Mock], password: str, caplog: pytest.LogCaptureFixture
) -> None:
    client, repository = auth_boundary
    legacy = _legacy_hash((PREFIX_72 + "-original-tail").encode("utf-8"))
    repository.get_by_email.return_value = _stored_user(legacy)
    response = _login(client, password)
    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_credentials"
    assert password not in response.text + caplog.text


def test_login_with_malformed_stored_hash_is_invalid_credentials(
    auth_boundary: tuple[TestClient, Mock],
) -> None:
    client, repository = auth_boundary
    repository.get_by_email.return_value = _stored_user("corrupt-hash")
    response = _login(client, "StrongPassw0rd!")
    assert response.status_code == 401
    assert response.json()["error_code"] == "invalid_credentials"


# --- Administrator provisioning CLI ------------------------------------------


@pytest.fixture
def provisioning(monkeypatch: pytest.MonkeyPatch):
    repository = Mock()
    repository.create.side_effect = lambda **fields: User(id=uuid.uuid4(), **fields)
    monkeypatch.setattr("app.services.auth_service.UserRepository", lambda session: repository)
    session_factory = MagicMock()
    monkeypatch.setattr("app.db.session.SessionLocal", session_factory)
    monkeypatch.setattr(
        sys, "argv", ["provision_admin", "--email", "admin@example.com", "--full-name", "Admin"]
    )

    def run(password: str) -> None:
        monkeypatch.setattr(provision_admin, "getpass", lambda prompt: password)
        provision_admin.main()

    return run, repository, session_factory


def test_provisioning_accepts_limit_and_assigns_admin(provisioning, capsys) -> None:
    run, repository, _ = provisioning
    password = "\u20ac" * 24
    run(password)
    stored = repository.create.call_args.kwargs
    assert stored["role"] is UserRole.ADMIN
    assert verify_password(password, stored["password_hash"])
    assert password not in capsys.readouterr().out


@pytest.mark.parametrize("password", ["a" * 73, "\u20ac" * 25, PREFIX_72 + "-suffix"])
def test_provisioning_rejects_over_limit_before_opening_a_session(
    provisioning, capsys, password: str
) -> None:
    run, repository, session_factory = provisioning
    with pytest.raises(SystemExit) as excinfo:
        run(password)
    assert excinfo.value.code == 2
    captured = capsys.readouterr()
    assert f"at most {PASSWORD_MAX_BYTES} bytes" in captured.err
    assert password not in captured.out + captured.err
    session_factory.assert_not_called()
    repository.create.assert_not_called()
