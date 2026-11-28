"""Password hashing and the policy for new passwords.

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

Strength rules (AUD-006) apply to NEW passwords only, through
``check_new_password``: account creation (``UserCreate``, used by the
administrator-only registration endpoint and the provisioning CLI) and any
future password-change path. Login never applies them: ``verify_password``
only enforces the byte limit, so accounts created under the earlier
eight-character rule keep signing in unchanged.
"""

from __future__ import annotations

import bcrypt

_BCRYPT_ROUNDS = 12

PASSWORD_MIN_CHARACTERS = 10
PASSWORD_MAX_BYTES = 72
# An email local part shorter than this is not checked: a one- or two-letter
# local part would reject almost every password while adding no protection.
_MIN_CHECKED_LOCAL_PART = 3

# A deliberately small, built-in deny list. It is compared case-insensitively
# against the whole password. Entries that the length/letter/digit rules
# already reject are kept so the list documents intent on its own.
COMMON_PASSWORDS: frozenset[str] = frozenset(
    {
        "password",
        "password1",
        "password12",
        "password123",
        "password1234",
        "passw0rd",
        "passw0rd123",
        "p@ssw0rd",
        "p@ssword1",
        "p@ssw0rd123",
        "password!1",
        "password1!",
        "123456789",
        "1234567890",
        "12345678910",
        "0123456789",
        "1q2w3e4r5t",
        "1qaz2wsx3edc",
        "q1w2e3r4t5",
        "qwerty123",
        "qwerty1234",
        "qwertyuiop",
        "qwertyuiop1",
        "asdfghjkl1",
        "zaq12wsx",
        "zaq1zaq1zaq1",
        "abc1234567",
        "abcd123456",
        "abcdef1234",
        "a1b2c3d4e5",
        "iloveyou1",
        "iloveyou12",
        "letmein123",
        "welcome123",
        "welcome1234",
        "changeme123",
        "trustno1trustno1",
        "admin12345",
        "administrator1",
        "admin123456",
        "doctor12345",
        "hospital123",
        "medical123",
        "mediflow123",
        "mediflow2026",
        "sunshine123",
        "football123",
        "baseball123",
        "princess123",
        "dragon12345",
        "monkey12345",
        "superman123",
        "starwars123",
        "computer123",
        "internet123",
        "secret12345",
        "summer2026",
        "winter2026",
        "spring2026",
        "autumn2026",
        "november2026",
    }
)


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


def check_new_password(plain_password: str, *, email: str | None = None) -> None:
    """Enforce the strength policy for a password that is about to be set.

    Call this for account creation and password changes, never at login.
    The byte limit is checked first, so an over-limit value reports that
    limit. Rules:

    * at least ``PASSWORD_MIN_CHARACTERS`` Unicode code points;
    * at least one letter and at least one digit (any script);
    * not one of ``COMMON_PASSWORDS`` (case-insensitive);
    * does not contain the email address's local part (case-insensitive),
      when that local part has at least three characters.

    Raises:
        PasswordPolicyError: the first rule the password breaks. Messages
            never contain the password or any part of it.
    """

    encode_password(plain_password)
    if len(plain_password) < PASSWORD_MIN_CHARACTERS:
        raise PasswordPolicyError(
            f"Password must be at least {PASSWORD_MIN_CHARACTERS} characters long."
        )
    if not any(ch.isalpha() for ch in plain_password) or not any(
        ch.isdigit() for ch in plain_password
    ):
        raise PasswordPolicyError("Password must contain at least one letter and one digit.")
    folded = plain_password.casefold()
    if folded in COMMON_PASSWORDS:
        raise PasswordPolicyError("Password is too common. Choose a less predictable password.")
    local_part = (email or "").rpartition("@")[0].casefold()
    if len(local_part) >= _MIN_CHECKED_LOCAL_PART and local_part in folded:
        raise PasswordPolicyError("Password must not contain the email address's name.")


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
