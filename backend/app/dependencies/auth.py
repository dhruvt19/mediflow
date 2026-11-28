"""Authentication dependencies: resolving the current user from a JWT.

A token is accepted only when it is well-formed and correctly signed for this
issuer and audience, its user still exists and is active, it was issued under
the user's current ``token_version`` (so "sign out everywhere" and account
changes revoke it), and its ``jti`` has not been revoked by a logout
(AUD-041).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt import PyJWTError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import InactiveUserError, InvalidTokenError
from app.core.logging import get_logger
from app.core.traffic import TrafficControls, get_traffic_controls
from app.core.traffic_middleware import client_address
from app.dependencies.db import get_db
from app.models.user import User
from app.repositories.revoked_token_repository import RevokedTokenRepository
from app.repositories.user_repository import UserRepository
from app.security.jwt import TokenPayload, decode_access_token
from app.security.oidc import OidcConfigurationError, OidcTokenVerifier
from app.services.auth_service import SingleSignOnUnavailableError

logger = get_logger(__name__)

# tokenUrl is only used to populate the "Authorize" button in the OpenAPI
# docs UI; it does not affect runtime token validation.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


@dataclass(frozen=True, slots=True)
class AuthenticatedSession:
    """The signed-in user together with the validated token they presented."""

    user: User
    token: TokenPayload


def get_authenticated_session(
    token: str = Depends(oauth2_scheme),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthenticatedSession:
    """Resolve and validate the bearer token and its user.

    Raises:
        InvalidTokenError: token is missing, malformed, expired, has an
            invalid signature, issuer or audience, no longer matches an
            existing user, was issued before the user's sessions were
            revoked, or was itself revoked by a logout.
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
    if payload.ver != (user.token_version or 0):
        raise InvalidTokenError()
    if RevokedTokenRepository(db).is_revoked(payload.jti):
        raise InvalidTokenError()
    if not user.is_active:
        raise InactiveUserError()
    return AuthenticatedSession(user=user, token=payload)


def get_current_user(session: AuthenticatedSession = Depends(get_authenticated_session)) -> User:
    """The authenticated user (see :func:`get_authenticated_session`)."""

    return session.user


# --- single sign-on (AUD-038) ---------------------------------------------------


def require_oidc_enabled(settings: Settings = Depends(get_settings)) -> None:
    """404 while ``OIDC_ENABLED`` is off, the same response as an unknown route.

    Declared first on the route, so it runs before the body is validated:
    a disabled endpoint never answers 422 and so never shows that it exists.
    """

    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)


@lru_cache(maxsize=1)
def _process_oidc_verifier() -> OidcTokenVerifier:
    # One verifier per process, so its cached JWK set is shared by every request.
    return OidcTokenVerifier.from_settings(get_settings())


def get_oidc_token_verifier() -> OidcTokenVerifier:
    """The process-wide ID token verifier (tests override this dependency).

    Raises:
        SingleSignOnUnavailableError: SSO is on but its configuration is unsafe
            (e.g. an ``http`` JWKS URL); the reason is logged, not returned.
    """

    try:
        return _process_oidc_verifier()
    except OidcConfigurationError:
        logger.error(
            "single sign-on is misconfigured", extra={"event": "auth.oidc.configuration_invalid"}
        )
        raise SingleSignOnUnavailableError() from None


def get_sign_in_traffic_controls() -> TrafficControls | None:
    """The process-wide usage controls; ``None`` when they are off (tests)."""

    return get_traffic_controls()


def limit_sign_in_attempts(
    request: Request,
    controls: TrafficControls | None = Depends(get_sign_in_traffic_controls),
) -> None:
    """Charge one sign-in attempt to the client's login bucket (AUD-009).

    The same ``ip:<client>`` bucket and ``TRAFFIC_LOGIN_PER_MINUTE`` limit as
    password login (``app.core.traffic_middleware``), with the same trusted
    proxy rule for ``X-Forwarded-For``. Password and SSO attempts from one
    client therefore share one budget. There is no per-account bucket: the
    account is known only after the token's signature has been verified,
    and a valid ID token cannot be guessed. Over the limit: 429 with
    ``Retry-After``.
    """

    if controls is None:
        return
    peer = request.client.host if request.client is not None else "unknown"
    address = client_address(
        peer,
        ",".join(request.headers.getlist("x-forwarded-for")),
        controls.settings.traffic_trusted_proxies,
    )
    controls.inbound("ip:" + address, login=True, ai=False)
