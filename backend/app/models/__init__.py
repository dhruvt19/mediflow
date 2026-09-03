"""SQLAlchemy ORM models (persistence layer).

Importing this package ensures every model is registered on
``Base.metadata`` — required for Alembic autogenerate to see all tables.
"""

from app.models.user import User

__all__ = ["User"]
