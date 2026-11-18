"""Authentication business logic.

Route handlers stay thin by delegating registration, login, and token
issuance to this service. The service owns the *rules* (e.g. "an inactive
user may not log in"); the repository owns *persistence*.
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    DuplicateEmailError,
    InactiveUserError,
    InvalidCredentialsError,
    PermissionDeniedError,
)
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate
from app.security.jwt import create_access_token
from app.security.password import dummy_password_hash, hash_password, verify_password


class AuthService:
    """Registration, login, and token-issuance use cases."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._users = UserRepository(session)

    def register_user(self, payload: UserCreate) -> User:
        """Public self-service registration permits only the doctor role."""
        if payload.role is not UserRole.DOCTOR:
            raise PermissionDeniedError("Administrator accounts require trusted provisioning.")
        return self._create_user(payload, role=UserRole.DOCTOR)

    def provision_admin(self, payload: UserCreate) -> User:
        """Operator-only use case, exposed solely through the local provisioning CLI.

        Filesystem/database operator access is the trust boundary. This method
        is never called by a public route, and the role is assigned here.
        """
        return self._create_user(payload, role=UserRole.ADMIN)

    def _create_user(self, payload: UserCreate, *, role: UserRole) -> User:
        password_hash = hash_password(payload.password)
        try:
            user = self._users.create(
                email=payload.email,
                password_hash=password_hash,
                full_name=payload.full_name,
                role=role,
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
        # Always run the real verifier. Skipping it for an unknown email makes
        # that path observably shorter than a wrong password for a real account.
        stored_hash = user.password_hash if user is not None else dummy_password_hash()
        try:
            password_matches = verify_password(password, stored_hash)
        except (TypeError, ValueError):
            password_matches = False
        if user is None or not password_matches:
            raise InvalidCredentialsError()
        if not user.is_active:
            raise InactiveUserError()
        return user

    def issue_access_token(self, user: User, settings: Settings) -> str:
        return create_access_token(user_id=user.id, role=user.role, settings=settings)
