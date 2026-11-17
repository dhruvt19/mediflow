"""Supported billing currencies and exact JSON integer limits.

This is an explicit product allowlist, not a claim to support every ISO code.
Scales follow ISO 4217 (SIX List One). Changes require matching frontend policy
and contract tests; existing ledger rows are never rescaled by this policy.
"""

from types import MappingProxyType

CURRENCY_EXPONENTS = MappingProxyType({"USD": 2, "EUR": 2, "GBP": 2, "INR": 2, "JPY": 0, "KWD": 3})
MAX_SAFE_MINOR = (1 << 53) - 1
MAX_INPUT_MINOR = 1_000_000_000_000


def normalize_currency(value: str) -> str:
    """Normalize supported ASCII codes; reject unknown and Unicode codes."""
    normalized = value.strip().upper()
    if not value.isascii() or normalized not in CURRENCY_EXPONENTS:
        raise ValueError("Unsupported currency. Choose USD, EUR, GBP, INR, JPY, or KWD.")
    return normalized
