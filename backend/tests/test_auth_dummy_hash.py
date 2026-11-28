"""Unknown-email login must still call the real password verifier."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.core.exceptions import InactiveUserError, InvalidCredentialsError
from app.models.enums import UserRole
from app.models.user import User
from app.security.password import dummy_password_hash, hash_password
from app.services.auth_service import AuthService


def _service(user: User | None) -> AuthService:
    service = AuthService(MagicMock())
    service._users.get_by_email = MagicMock(return_value=user)  # noqa: SLF001
    # Lockout bookkeeping (AUD-041) is covered by tests/test_login_lockout.py.
    service._users.register_failed_login = MagicMock(return_value=None)  # noqa: SLF001
    service._users.reset_failed_logins = MagicMock()  # noqa: SLF001
    return service


def _user(password_hash: str, *, active: bool = True) -> User:
    return User(
        email="doctor@example.com",
        password_hash=password_hash,
        full_name="Synthetic Doctor",
        role=UserRole.DOCTOR,
        is_active=active,
    )


def test_unknown_email_verifies_the_dummy_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def spy(plain_password: str, password_hash: str) -> bool:
        seen.append(password_hash)
        assert plain_password == "whatever-password"
        return False

    monkeypatch.setattr("app.services.auth_service.verify_password", spy)
    with pytest.raises(InvalidCredentialsError, match="Incorrect email or password"):
        _service(None).authenticate("missing@example.com", "whatever-password")
    assert seen == [dummy_password_hash()]


def test_unknown_email_is_rejected_even_if_the_dummy_hash_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.auth_service.verify_password", lambda _plain, _hashed: True)
    with pytest.raises(InvalidCredentialsError, match="Incorrect email or password"):
        _service(None).authenticate("missing@example.com", "whatever-password")


def test_existing_user_verifies_the_stored_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = hash_password("Synthetic-only-password-12")
    seen: list[str] = []

    def spy(plain_password: str, password_hash: str) -> bool:
        seen.append(password_hash)
        assert plain_password == "Synthetic-only-password-12"
        return True

    monkeypatch.setattr("app.services.auth_service.verify_password", spy)
    user = _service(_user(stored)).authenticate("doctor@example.com", "Synthetic-only-password-12")
    assert seen == [stored]
    assert user.email == "doctor@example.com"


def test_wrong_password_for_a_real_user_stays_generic(monkeypatch: pytest.MonkeyPatch) -> None:
    stored = hash_password("Synthetic-only-password-12")
    monkeypatch.setattr("app.services.auth_service.verify_password", lambda _plain, _hashed: False)
    with pytest.raises(InvalidCredentialsError, match="Incorrect email or password"):
        _service(_user(stored)).authenticate("doctor@example.com", "wrong-password")


def test_inactive_user_with_a_matching_password_is_inactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stored = hash_password("Synthetic-only-password-12")
    monkeypatch.setattr("app.services.auth_service.verify_password", lambda _plain, _hashed: True)
    with pytest.raises(InactiveUserError):
        _service(_user(stored, active=False)).authenticate(
            "doctor@example.com", "Synthetic-only-password-12"
        )


def test_verifier_failure_is_a_generic_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_plain: str, _hashed: str) -> bool:
        raise ValueError("hasher failed without the password")

    monkeypatch.setattr("app.services.auth_service.verify_password", boom)
    with pytest.raises(InvalidCredentialsError, match="Incorrect email or password"):
        _service(None).authenticate("missing@example.com", "whatever-password")


def test_dummy_hash_is_a_real_bcrypt_hash() -> None:
    hashed = dummy_password_hash()
    assert hashed.startswith("$2")
    assert dummy_password_hash() is hashed
