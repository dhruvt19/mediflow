"""Authentication business logic.

Route handlers stay thin by delegating registration, login, and token
issuance to this service. The service owns the *rules* (e.g. "an inactive
user may not log in"); the repository owns *persistence*.
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import DuplicateEmailError, InactiveUserError, InvalidCredentialsError
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate
from app.security.jwt import create_access_token
from app.security.password import hash_password, verify_password


class AuthService:
    """Registration, login, and token-issuance use cases."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._users = UserRepository(session)

    def register_user(self, payload: UserCreate) -> User:
        """Create a new user account.

        Note (Phase 1 scope): there is no admin-provisioning UI yet, so this
        endpoint is intentionally open so the platform is bootstrappable and
        testable. Restricting account creation to admin-only provisioning is
        a natural hardening step for a later phase, not a Phase 1 concern.
        """

        password_hash = hash_password(payload.password)
        try:
            user = self._users.create(
                email=payload.email,
                password_hash=password_hash,
                full_name=payload.full_name,
                role=payload.role,
            )
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateEmailError() from exc
        self._session.commit()
        return user

    def authenticate(self, email: str, password: str) -> User:
        """Validate credentials and return the authenticated user.

        Raises:
            InvalidCredentialsError: unknown email or wrong password.
            InactiveUserError: credentials are correct but the account is
                deactivated.
        """

        user = self._users.get_by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise InvalidCredentialsError()
        if not user.is_active:
            raise InactiveUserError()
        return user

    def issue_access_token(self, user: User, settings: Settings) -> str:
        return create_access_token(user_id=user.id, role=user.role, settings=settings)
