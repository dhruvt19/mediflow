"""Authentication endpoints: registration, login."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.config import Settings, get_settings
from app.dependencies.services import get_auth_service
from app.schemas.auth import Token
from app.schemas.user import UserCreate, UserPublic
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserCreate,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    """Create a new doctor or admin account.

    Phase 1 scope note: open self-registration is used only to make the
    platform bootstrappable/testable before any admin-provisioning UI
    exists. Restricting this to admin-only provisioning is expected
    hardening for a later phase.
    """

    user = auth_service.register_user(payload)
    return UserPublic.model_validate(user)


@router.post("/login", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> Token:
    """Authenticate with email (as ``username``) and password.

    Returns a JWT access token scoped to the user's role.
    """

    user = auth_service.authenticate(email=form_data.username, password=form_data.password)
    access_token = auth_service.issue_access_token(user, settings)
    return Token(access_token=access_token)
