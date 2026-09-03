"""Constrained domain value types shared by models and schemas.

Kept separate from ``app.models.user`` so that API schemas can import the
same enum without depending on the persistence layer.
"""

from __future__ import annotations

from enum import Enum


class UserRole(str, Enum):
    """The set of roles supported in Phase 1.

    Additional roles (e.g. nurse, receptionist) will be introduced in later
    phases only if the roadmap document explicitly requires them.
    """

    DOCTOR = "doctor"
    ADMIN = "admin"
