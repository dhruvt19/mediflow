"""Password hashing.

Uses bcrypt directly (rather than the increasingly unmaintained ``passlib``)
for hashing and constant-time verification. Plaintext passwords are never
persisted or logged.

Password policy (one policy for every entry point):

* Minimum length is counted in Unicode code points (``PASSWORD_MIN_CHARACTERS``)
  and enforced by the request schema.
* Maximum length is counted in UTF-8 bytes (``PASSWORD_MAX_BYTES``) and enforced
  here, because bcrypt reads at most 72 bytes of input and ignores the rest.
  A multibyte character uses 2-4 bytes, so fewer than 72 characters can reach
  the limit.
* Input above the limit is rejected, never truncated. Hashing raises
  ``PasswordPolicyError``; verification returns ``False``. A stored bcrypt hash
  can only confirm the first 72 bytes of a password, so accepting a longer
  candidate would make every password with the same 72-byte prefix equivalent.
"""

from __future__ import annotations

import bcrypt

_BCRYPT_ROUNDS = 12

PASSWORD_MIN_CHARACTERS = 8
PASSWORD_MAX_BYTES = 72


class PasswordPolicyError(ValueError):
    """The password cannot be hashed or verified without losing input.

    Messages never contain the password or any part of it.
    """


def encode_password(plain_password: str) -> bytes:
    """Return the exact UTF-8 bytes that bcrypt receives.

    Raises:
        PasswordPolicyError: the text is not encodable as UTF-8 (for example a
            lone surrogate), or its UTF-8 form exceeds ``PASSWORD_MAX_BYTES``.
    """

    try:
        encoded: bytes | None = plain_password.encode("utf-8")
    except UnicodeEncodeError:
        encoded = None
    # Raise outside the ``except`` block: UnicodeEncodeError holds the full
    # password in ``.object`` and must not be chained into tracebacks.
    if encoded is None:
        raise PasswordPolicyError("Password must be valid Unicode text.")
    if len(encoded) > PASSWORD_MAX_BYTES:
        raise PasswordPolicyError(
            f"Password must be at most {PASSWORD_MAX_BYTES} bytes when UTF-8 encoded."
        )
    return encoded


_DUMMY_PASSWORD_HASH: str | None = None


def dummy_password_hash() -> str:
    """Return a valid bcrypt hash for login attempts with no matching account.

    The hash is created once per process from a fixed non-credential string.
    Callers must still reject the attempt when no user row exists, even if
    verification of this hash returns true.
    """

    global _DUMMY_PASSWORD_HASH
    if _DUMMY_PASSWORD_HASH is None:
        _DUMMY_PASSWORD_HASH = hash_password("not-a-user-account")
    return _DUMMY_PASSWORD_HASH


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password for storage. Never store the plaintext.

    Raises:
        PasswordPolicyError: the password violates ``encode_password``. Request
            schemas reject such input first; this is a defence in depth.
    """

    salt = bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(encode_password(plain_password), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash.

    Returns ``False`` (rather than raising) for a malformed/corrupt hash and
    for a candidate that violates the byte limit, so that callers can treat
    verification failures uniformly.
    """

    try:
        candidate = encode_password(plain_password)
    except PasswordPolicyError:
        return False
    try:
        return bcrypt.checkpw(candidate, password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False
