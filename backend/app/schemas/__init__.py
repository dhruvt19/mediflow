"""Pydantic request/response schemas (API contracts).

These models are intentionally separate from the SQLAlchemy models in
``app.models`` — the API contract must be able to evolve independently of
the persistence layer.
"""
