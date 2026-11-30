"""Endpoints about the currently authenticated user, plus a minimal
admin-only user directory listing (Phase 2 addition — needed so an admin
can pick an active doctor when creating an encounter or appointment)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.dependencies.auth import get_current_user
from app.dependencies.rbac import require_admin
from app.dependencies.services import get_user_service
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.pagination import Page, PaginationParams, pagination_params
from app.schemas.user import UserPublic
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me", response_model=UserPublic)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return the profile of the currently authenticated user."""

    return UserPublic.model_validate(current_user)


@router.get("", response_model=Page[UserPublic])
def list_users(  # require_admin guard, unread  # pylint: disable=unused-argument
    role: UserRole | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=100),
    pagination: PaginationParams = Depends(pagination_params),
    current_user: User = Depends(require_admin),
    user_service: UserService = Depends(get_user_service),
) -> Page[UserPublic]:
    """Admin-only directory listing (active users only), e.g. to populate a
    doctor-selection dropdown when creating an encounter or appointment."""

    items, total = user_service.list_users(
        limit=pagination.limit, offset=pagination.offset, role=role, search=search
    )
    return Page(
        items=[UserPublic.model_validate(item) for item in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )
