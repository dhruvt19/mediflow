"""Authentication endpoints: administrator account creation, login (password or
single sign-on), logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.config import Settings, get_settings
from app.dependencies.auth import (
    AuthenticatedSession,
    get_authenticated_session,
    get_oidc_token_verifier,
    limit_sign_in_attempts,
    require_oidc_enabled,
)
from app.dependencies.rbac import require_admin
from app.dependencies.services import get_auth_service
from app.models.user import User
from app.schemas.auth import OidcExchangeRequest, Token
from app.schemas.user import UserCreate, UserPublic
from app.security.oidc import OidcTokenVerifier
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserPublic, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserCreate,
    current_user: User = Depends(require_admin),
    auth_service: AuthService = Depends(get_auth_service),
) -> UserPublic:
    """Create a doctor or administrator account. Administrators only (AUD-006).

    No token returns 401 and a non-admin token returns 403. Both happen
    before the payload is validated against the schema, so anonymous callers
    learn nothing about the password policy. The first administrator is
    created with ``python -m app.provision_admin``.
    """

    user = auth_service.create_user(payload, created_by=current_user)
    return UserPublic.model_validate(user)


@router.post("/login", response_model=Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> Token:
    """Authenticate with email (as ``username``) and password.

    Returns a JWT access token scoped to the user's role. The new-password
    policy is never applied here, so existing passwords keep working.
    """

    user = auth_service.authenticate(email=form_data.username, password=form_data.password)
    access_token = auth_service.issue_access_token(user, settings)
    return Token(access_token=access_token)


@router.post(
    "/oidc/exchange",
    response_model=Token,
    # Order matters: a disabled endpoint answers 404 before anything else.
    dependencies=[Depends(require_oidc_enabled), Depends(limit_sign_in_attempts)],
)
def exchange_oidc_id_token(
    payload: OidcExchangeRequest,
    verifier: OidcTokenVerifier = Depends(get_oidc_token_verifier),
    auth_service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings),
) -> Token:
    """Exchange an identity-provider ID token for a session (single sign-on, AUD-038).

    The BFF calls this after its Authorization Code + PKCE flow, with the ID
    token and the nonce it generated. The response is the same session as
    password login. 404 while ``OIDC_ENABLED`` is off. Accounts are never
    created here: the token must match an administrator-created account.
    """

    user = auth_service.authenticate_oidc(
        id_token=payload.id_token, nonce=payload.nonce, verifier=verifier
    )
    return Token(access_token=auth_service.issue_access_token(user, settings))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    session: AuthenticatedSession = Depends(get_authenticated_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> Response:
    """Revoke the presented access token server-side (AUD-041).

    Clearing the browser cookie alone left the token valid until it expired;
    after this call the same token is refused everywhere.
    """

    auth_service.logout(session.user, jti=session.token.jti, expires_at=session.token.exp)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(
    session: AuthenticatedSession = Depends(get_authenticated_session),
    auth_service: AuthService = Depends(get_auth_service),
) -> Response:
    """Revoke every access token of the signed-in user, on every device."""

    auth_service.revoke_all_sessions(session.user.id, actor=session.user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
