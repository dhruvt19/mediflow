"""Authentication business logic.

Route handlers stay thin by delegating registration, login, and token
issuance to this service. The service owns the *rules* (e.g. "an inactive
user may not log in"); the repository owns *persistence*.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AppError,
    DuplicateEmailError,
    InactiveUserError,
    InvalidCredentialsError,
    PermissionDeniedError,
)
from app.core.logging import get_logger
from app.models.enums import AuditAction, AuditOutcome, UserRole
from app.models.user import User
from app.repositories.revoked_token_repository import RevokedTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import UserCreate
from app.security.jwt import create_access_token
from app.security.oidc import (
    OidcKeysUnavailableError,
    OidcTokenError,
    OidcTokenVerifier,
    VerifiedIdentity,
)
from app.security.password import dummy_password_hash, hash_password, verify_password
from app.services.audit_service import AuditService

logger = get_logger(__name__)

# Roles an authenticated administrator may assign through ``create_user``.
ADMIN_CREATABLE_ROLES: frozenset[UserRole] = frozenset({UserRole.DOCTOR, UserRole.ADMIN})

#: The one message every refused single sign-on gets (AUD-038). It never says
#: which check failed, whether the account exists or whether it is locked.
SSO_REFUSED_MESSAGE = "Single sign-on could not be completed."
#: ``auth_method`` recorded on single sign-on audit events.
AUTH_METHOD_OIDC = "oidc"
#: Columns written when a first single sign-on links the account.
_OIDC_LINK_FIELDS = ("oidc_issuer", "oidc_subject")


class SingleSignOnUnavailableError(AppError):
    """The identity provider's keys cannot be fetched, or SSO is misconfigured."""

    status_code = 503
    error_code = "sso_unavailable"

    def __init__(self) -> None:
        super().__init__("Single sign-on is temporarily unavailable. Try again later.")


def _sso_refused(reason: str) -> InvalidCredentialsError:
    """The client-facing refusal; ``reason`` (a fixed code) goes to the log only."""

    logger.warning(
        "single sign-on refused", extra={"event": "auth.oidc.refused", "error_code": reason}
    )
    return InvalidCredentialsError(SSO_REFUSED_MESSAGE)


class AuthService:
    """Account creation, login, and token-issuance use cases."""

    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._users = UserRepository(session)
        self._revoked = RevokedTokenRepository(session)
        self._audit = AuditService(session)

    def create_user(self, payload: UserCreate, *, created_by: User) -> User:
        """Create an account on behalf of an authenticated administrator (AUD-006).

        There is no self-service registration. The route already requires the
        admin role; this check keeps the rule in the service as well, so no
        other caller can create accounts without an administrator.

        Raises:
            PermissionDeniedError: ``created_by`` is not an active
                administrator, or the requested role is not assignable.
        """
        if created_by.role is not UserRole.ADMIN or not created_by.is_active:
            raise PermissionDeniedError("Only an administrator can create accounts.")
        if payload.role not in ADMIN_CREATABLE_ROLES:
            raise PermissionDeniedError("This role cannot be assigned.")
        return self._create_user(payload, role=payload.role)

    def provision_admin(self, payload: UserCreate) -> User:
        """Operator-only use case, exposed solely through the local provisioning CLI.

        Filesystem/database operator access is the trust boundary. This method
        is never called by a public route, and the role is assigned here. It
        bootstraps the first administrator, who can then create accounts.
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

    def authenticate(self, email: str, password: str, *, now: datetime | None = None) -> User:
        """Validate credentials and return the authenticated user.

        Per-account lockout (AUD-041): after ``login_lockout_threshold``
        consecutive wrong passwords the account refuses sign-in for
        ``login_lockout_minutes``, even with the right password. This stops
        password guessing spread across many addresses, which the per-IP
        rate limit cannot see. A locked account gets exactly the same
        response as a wrong password, so the lock never confirms that the
        account exists or that a guess was right; the lock is audited.

        Raises:
            InvalidCredentialsError: unknown email, wrong password, or a
                locked account.
            InactiveUserError: credentials are correct but the account is
                deactivated.
        """

        now = now or datetime.now(UTC)

        user = self._users.get_by_email(email)
        # Always run the real verifier. Skipping it for an unknown email makes
        # that path observably shorter than a wrong password for a real account.
        stored_hash = user.password_hash if user is not None else dummy_password_hash()
        try:
            password_matches = verify_password(password, stored_hash)
        except (TypeError, ValueError):
            password_matches = False
        if user is None:
            raise InvalidCredentialsError()
        if user.locked_until is not None and user.locked_until > now:
            raise InvalidCredentialsError()
        if not password_matches:
            self._record_failed_login(user, now=now)
            raise InvalidCredentialsError()
        if not user.is_active:
            raise InactiveUserError()
        if (user.failed_login_count or 0) > 0 or user.locked_until is not None:
            self._users.reset_failed_logins(user.id)
            self._session.commit()
        return user

    def _record_failed_login(self, user: User, *, now: datetime) -> None:
        """Count the failure and commit it now: the request ends in an error."""

        threshold = self._settings.login_lockout_threshold
        locked_until = self._users.register_failed_login(
            user.id,
            threshold=threshold,
            lock_for=timedelta(minutes=self._settings.login_lockout_minutes),
            now=now,
        )
        if locked_until is not None:
            self._audit.record(
                actor_id=user.id,
                action=AuditAction.AUTH_ACCOUNT_LOCKED.value,
                entity_type="user",
                entity_id=user.id,
                metadata={"locked_until": locked_until.isoformat(), "threshold": threshold},
            )
            logger.warning(
                "account locked after repeated failed sign-ins",
                extra={"threshold": threshold},
            )
        self._session.commit()

    # -- single sign-on (AUD-038) -------------------------------------------

    def authenticate_oidc(
        self,
        *,
        id_token: str,
        nonce: str,
        verifier: OidcTokenVerifier,
        now: datetime | None = None,
    ) -> User:
        """Sign in with an ID token the BFF received from the identity provider.

        The user is found by the stored link (``oidc_issuer`` +
        ``oidc_subject``). Without one, the first sign-in links the existing
        **active** account with the same email, ignoring case. No account is
        ever created: accounts stay administrator-created (AUD-006). Once
        linked, the user is found by the subject even if the email changes.

        A locked or deactivated account is refused exactly like password
        login: 401 ``invalid_credentials`` and 403 ``inactive_user``. Every
        other refusal is the same 401 with :data:`SSO_REFUSED_MESSAGE`. Each
        ID token is accepted once: its fingerprint is recorded with the
        revoked tokens until it expires, so a captured token cannot be
        replayed against the API.

        Raises:
            InvalidCredentialsError: the token is refused or replayed; it
                matches no account, several, or one linked to another IdP
                account; or the account is locked.
            InactiveUserError: the account is deactivated.
            SingleSignOnUnavailableError: the IdP's signing keys are unavailable.
        """

        now = now or datetime.now(UTC)
        identity = self._verify_id_token(verifier, id_token=id_token, nonce=nonce)
        if self._revoked.is_revoked(identity.fingerprint):
            raise _sso_refused("replayed_token")
        user, first_sign_in = self._resolve_oidc_user(identity)
        self._ensure_may_sign_in(user, now=now)
        if first_sign_in:
            self._link_oidc_identity(user, identity)
        self._revoked.revoke(
            jti=identity.fingerprint, user_id=user.id, expires_at=identity.expires_at
        )
        self._audit.record(
            actor_id=user.id,
            action=AuditAction.AUTH_SIGNED_IN.value,
            entity_type="user",
            entity_id=user.id,
            metadata={
                "auth_method": AUTH_METHOD_OIDC,
                "fields_updated": list(_OIDC_LINK_FIELDS) if first_sign_in else [],
            },
        )
        self._session.commit()
        return user

    @staticmethod
    def _verify_id_token(
        verifier: OidcTokenVerifier, *, id_token: str, nonce: str
    ) -> VerifiedIdentity:
        try:
            return verifier.verify(id_token, nonce=nonce)
        except OidcTokenError as exc:
            raise _sso_refused(exc.reason.value) from None
        except OidcKeysUnavailableError:
            logger.error(
                "identity provider signing keys unavailable",
                extra={"event": "auth.oidc.keys_unavailable"},
            )
            raise SingleSignOnUnavailableError() from None

    def _resolve_oidc_user(self, identity: VerifiedIdentity) -> tuple[User, bool]:
        """The user for ``identity`` and whether this sign-in must link it."""

        linked = self._users.get_by_oidc_identity(issuer=identity.issuer, subject=identity.subject)
        if linked is not None:
            return linked, False
        matches = self._users.find_by_email_case_insensitive(identity.email)
        if len(matches) != 1:
            raise _sso_refused("ambiguous_account" if matches else "unknown_account")
        user = matches[0]
        if user.oidc_issuer is not None or user.oidc_subject is not None:
            # The account is linked to another IdP account. Re-linking by
            # email would let whoever now holds that address take it over.
            self._refuse_sign_in(user, error_code="oidc_identity_mismatch")
            raise _sso_refused("oidc_identity_mismatch")
        return user, True

    def _ensure_may_sign_in(self, user: User, *, now: datetime) -> None:
        """Apply password login's account rules: locked first, then inactive."""

        if user.locked_until is not None and user.locked_until > now:
            self._refuse_sign_in(user, error_code="account_locked")
            raise _sso_refused("account_locked")
        if not user.is_active:
            self._refuse_sign_in(user, error_code=InactiveUserError.error_code)
            raise InactiveUserError()

    def _link_oidc_identity(self, user: User, identity: VerifiedIdentity) -> None:
        try:
            linked = self._users.link_oidc_identity(
                user.id, issuer=identity.issuer, subject=identity.subject
            )
        except IntegrityError:
            # Another user already holds this IdP account (a concurrent first
            # sign-in won the unique constraint).
            self._session.rollback()
            raise _sso_refused("oidc_link_conflict") from None
        if not linked:
            # The account was linked concurrently; this sign-in does not overwrite it.
            self._session.rollback()
            raise _sso_refused("oidc_link_conflict")

    def _refuse_sign_in(self, user: User, *, error_code: str) -> None:
        """Audit a refused single sign-on of a known account and commit it now."""

        self._audit.record(
            actor_id=user.id,
            action=AuditAction.AUTH_SIGN_IN_REFUSED.value,
            entity_type="user",
            entity_id=user.id,
            outcome=AuditOutcome.FAILURE,
            metadata={"auth_method": AUTH_METHOD_OIDC, "error_code": error_code},
        )
        self._session.commit()

    def logout(self, user: User, *, jti: str, expires_at: datetime) -> None:
        """Revoke one access token server-side (AUD-041).

        The token stays refused until it would have expired anyway; rows for
        tokens past that point are purged on the way.
        """

        self._revoked.revoke(jti=jti, user_id=user.id, expires_at=expires_at)
        self._revoked.purge_expired(now=datetime.now(UTC))
        self._audit.record(
            actor_id=user.id,
            action=AuditAction.AUTH_LOGGED_OUT.value,
            entity_type="user",
            entity_id=user.id,
        )
        self._session.commit()

    def revoke_all_sessions(self, user_id: uuid.UUID, *, actor: User) -> int:
        """Invalidate every access token of ``user_id`` ("sign out everywhere")."""

        version = self._users.bump_token_version(user_id)
        self._audit.record(
            actor_id=actor.id,
            action=AuditAction.AUTH_SESSIONS_REVOKED.value,
            entity_type="user",
            entity_id=user_id,
            metadata={"token_version": version},
        )
        self._session.commit()
        return version

    def issue_access_token(self, user: User, settings: Settings) -> str:
        return create_access_token(
            user_id=user.id,
            role=user.role,
            settings=settings,
            token_version=user.token_version or 0,
        )
