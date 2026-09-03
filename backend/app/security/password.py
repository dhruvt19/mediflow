"""Password hashing.

Uses bcrypt directly (rather than the increasingly unmaintained ``passlib``)
for hashing and constant-time verification. Plaintext passwords are never
persisted or logged.
"""

from __future__ import annotations

import bcrypt

_BCRYPT_ROUNDS = 12


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password for storage. Never store the plaintext."""

    salt = bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash.

    Returns ``False`` (rather than raising) for a malformed/corrupt hash so
    that callers can treat verification failures uniformly.
    """

    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
