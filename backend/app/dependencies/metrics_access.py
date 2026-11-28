"""Who may read operational metrics (AUD-028).

The metrics endpoints used to be public. They are now readable by:

* a scraper presenting ``Authorization: Bearer <METRICS_TOKEN>`` (compared in
  constant time; disabled while ``METRICS_TOKEN`` is empty), or
* a signed-in administrator, validated exactly like any API call (signature,
  token version, revocation, active account).
"""

from __future__ import annotations

import hmac

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import InactiveUserError, InvalidTokenError, PermissionDeniedError
from app.dependencies.auth import get_authenticated_session
from app.dependencies.db import get_db
from app.models.enums import UserRole


def bearer_token(request: Request) -> str | None:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    value = value.strip()
    return value if scheme.lower() == "bearer" and value else None


def is_metrics_scraper(token: str | None, settings: Settings) -> bool:
    expected = settings.metrics_token
    return bool(token and expected) and hmac.compare_digest(
        str(token).encode("utf-8"), expected.encode("utf-8")
    )


def is_metrics_reader(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> bool:
    """Like :func:`require_metrics_reader`, but answers instead of refusing.

    For public endpoints that show detail only to operators: a missing or
    invalid token is simply an anonymous caller.
    """

    token = bearer_token(request)
    if token is None:
        return False
    if is_metrics_scraper(token, settings):
        return True
    try:
        session = get_authenticated_session(token=token, settings=settings, db=db)
    except (InvalidTokenError, InactiveUserError):
        return False
    return session.user.role is UserRole.ADMIN


def require_metrics_reader(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    """Allow the configured scraper token or an administrator; refuse everyone else."""

    token = bearer_token(request)
    if token is None:
        raise InvalidTokenError()
    if is_metrics_scraper(token, settings):
        return
    session = get_authenticated_session(token=token, settings=settings, db=db)
    if session.user.role is not UserRole.ADMIN:
        raise PermissionDeniedError()
