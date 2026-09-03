"""Reusable role-based authorization.

Route handlers must never contain ``if user.role == ...`` checks. Instead,
declare the roles allowed to call an endpoint once, as a dependency:

    @router.get("/admin/reports")
    def list_reports(current_user: User = Depends(require_admin)) -> ...:
        ...

Adding a new role in a later phase only means adding a new
``require_<role>`` dependency (or passing an extra role into
``require_role``) — no existing endpoint needs to change.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends

from app.core.exceptions import PermissionDeniedError
from app.dependencies.auth import get_current_user
from app.models.enums import UserRole
from app.models.user import User


def require_role(*allowed_roles: UserRole) -> Callable[..., User]:
    """Build a dependency that only allows the given roles through.

    Any authenticated user reaching this dependency has already passed
    :func:`get_current_user`, so an unauthenticated caller has already been
    rejected with 401 before role-checking is ever reached.
    """

    if not allowed_roles:
        raise ValueError("require_role() needs at least one allowed role")

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise PermissionDeniedError(
                f"This action requires one of the following roles: "
                f"{', '.join(role.value for role in allowed_roles)}."
            )
        return current_user

    return _dependency


# Pre-built, commonly used role dependencies.
require_doctor = require_role(UserRole.DOCTOR)
require_admin = require_role(UserRole.ADMIN)
require_any_role = require_role(UserRole.DOCTOR, UserRole.ADMIN)
