"""FastAPI factories that wire request-scoped services with their
dependencies (e.g. a database session). Kept separate from the service
classes themselves so ``app.services`` has no framework dependency."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.dependencies.db import get_db
from app.services.auth_service import AuthService


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    return AuthService(db)
