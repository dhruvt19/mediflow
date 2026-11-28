"""Dependency provider for read-access auditing (AUD-007)."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.services.access_audit_service import AccessAuditService


def get_access_audit_service(db: Session = Depends(get_db)) -> AccessAuditService:
    """Bound to the request's session (FastAPI resolves ``get_db`` once per request)."""

    return AccessAuditService(db)
