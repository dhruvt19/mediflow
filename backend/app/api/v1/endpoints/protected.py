"""Minimal role-specific protected endpoints.

These exist to prove out the RBAC mechanism end-to-end for Phase 1. Real
doctor/admin functionality (patients, encounters, documentation, user
management, etc.) is introduced in later phases.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies.rbac import require_admin, require_doctor
from app.models.user import User

router = APIRouter(tags=["protected"])


class ProtectedMessage(BaseModel):
    message: str


@router.get("/doctor/ping", response_model=ProtectedMessage)
def doctor_ping(current_user: User = Depends(require_doctor)) -> ProtectedMessage:
    return ProtectedMessage(message=f"Hello, Dr. {current_user.full_name}.")


@router.get("/admin/ping", response_model=ProtectedMessage)
def admin_ping(current_user: User = Depends(require_admin)) -> ProtectedMessage:
    return ProtectedMessage(message=f"Hello, {current_user.full_name} (admin).")
