"""Canonical identity normalization (Phase 11A hardening, P1-12).

There must be exactly one policy for turning a raw identity attribute into a
comparable canonical form. Before this module existed, the SQL candidate query
and the Python comparison normalized phones differently: the SQL expression
stripped only ``-``, `` `` and ``.`` while Python stripped every non-digit,
so a stored ``+1-555-0100`` compared equal to a probe ``15550100`` only by
accident. Candidate lookup and candidate comparison now share this policy.

Each ``canonical_*`` function has a documented PostgreSQL expression
(:data:`SQL_*`) that is asserted to agree with it over a representative input
matrix by ``tests/test_identity_normalization.py``. The Python functions are
the specification; the SQL expressions must reproduce them exactly.

This module is pure: no imports from ``app.services``, ``app.repositories`` or
``app.models``, so both layers can depend on it without inverting anything.
"""

from __future__ import annotations

import hashlib
import re

#: Matches every character that is not a digit. ``canonical_phone`` removes
#: them all, including a leading ``+``.
_NON_DIGIT = re.compile(r"\D")

#: PostgreSQL expression reproducing :func:`canonical_phone` on a column.
SQL_PHONE = r"regexp_replace({column}, '\D', '', 'g')"

#: PostgreSQL expression reproducing :func:`canonical_email` on a column.
SQL_EMAIL = "lower(btrim({column}))"

#: PostgreSQL expression reproducing :func:`canonical_last_name` on a column:
#: collapse runs of whitespace, trim, then lower-case.
SQL_LAST_NAME = r"lower(btrim(regexp_replace({column}, '\s+', ' ', 'g')))"

#: Regex patterns shared between the Python canonicalizers and the SQL
#: expressions, so the two cannot drift apart silently.
SQL_NON_DIGIT_PATTERN = r"\D"
SQL_WHITESPACE_PATTERN = r"\s+"


def canonical_phone(value: str | None) -> str:
    """Digits only. ``+1 (555) 555-0100`` and ``15555550100`` agree."""

    return _NON_DIGIT.sub("", value or "")


def canonical_email(value: str | None) -> str:
    """Trimmed and lower-cased. Mirrors ``lower(btrim(col))``."""

    return (value or "").strip().lower()


def canonical_last_name(value: str | None) -> str:
    """Whitespace-collapsed, trimmed, lower-cased.

    Mirrors ``lower(btrim(regexp_replace(col, '\\s+', ' ', 'g')))``.
    """

    return " ".join((value or "").split()).lower()


def canonical_identity_key(
    *,
    last_name: str | None,
    date_of_birth: object,
    phone_number: str | None,
) -> str:
    """A stable serialization key for one identity tuple.

    Used to serialize concurrent registration of the same person (P0-3) via a
    PostgreSQL transaction-scoped advisory lock. The key is derived with SHA-256
    so every application instance computes the same value.

    **Email is deliberately not part of this key.** The tuple that defines
    "the same person" for duplicate purposes is name + date of birth + phone -
    the same tuple ``PatientMatchingService`` treats as the demographic
    identity plus a strong identifier. Including email would let the same
    person be registered concurrently under two spellings of their address and
    escape the lock entirely. It is a *concurrency* key, not a deduplication
    guarantee on its own.
    """

    parts = (
        canonical_last_name(last_name),
        str(date_of_birth),
        canonical_phone(phone_number),
    )
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    # 63-bit positive integer: fits PostgreSQL's bigint advisory-lock key.
    return str(int(digest[:16], 16) & 0x7FFFFFFFFFFFFFFF)


def identity_lock_key(identity_key: str) -> int:
    """The ``pg_advisory_xact_lock`` key for a canonical identity key."""

    return int(identity_key)
