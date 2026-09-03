"""Authentication dependencies: resolving the current user from a JWT."""

from __future__ import annotations

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from jwt import PyJWTError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import InactiveUserError, InvalidTokenError
from app.dependencies.db import get_db
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.jwt import decode_access_token

# tokenUrl is only used to populate the "Authorize" button in the OpenAPI
# docs UI; it does not affect runtime token validation.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and validate the current user from the bearer token.

    Raises:
        InvalidTokenError: token is missing, malformed, expired, has an
            invalid signature, or no longer matches an existing user.
        InactiveUserError: the token is valid but the account has since
            been deactivated.
    """

    try:
        payload = decode_access_token(token, settings=settings)
    except PyJWTError as exc:
        raise InvalidTokenError() from exc

    user = UserRepository(db).get_by_id(payload.sub)
    if user is None:
        raise InvalidTokenError()
    if not user.is_active:
        raise InactiveUserError()
    return user
