"""Prevent write-only credentials from entering serialized validation details."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_SENSITIVE_NAMES = frozenset(
    {
        "password",
        "passwordhash",
        "jwt",
        "passwordconfirmation",
        "confirmpassword",
        "passwd",
        "pwd",
        "accesstoken",
        "refreshtoken",
        "token",
        "bearer",
        "bearertoken",
        "authorization",
        "credentials",
        "jwtsecret",
        "jwtsecretkey",
        "secret",
        "apikey",
        "clientsecret",
        "privatekey",
    }
)


def _sensitive_name(value: object) -> bool:
    name = re.sub(r"[^a-z0-9]", "", str(value).casefold())
    return (
        name in _SENSITIVE_NAMES
        or "password" in name
        or name.endswith(("token", "secret", "secretkey", "apikey", "credentials", "authorization"))
    )


def _credential_values(value: object, *, sensitive: bool = False) -> set[str]:
    values: set[str] = set()
    pending = [(value, sensitive)]
    while pending:
        item, protected = pending.pop()
        if isinstance(item, Mapping):
            pending.extend(
                (child, protected or _sensitive_name(key)) for key, child in item.items()
            )
        elif isinstance(item, list | tuple):
            pending.extend((child, protected) for child in item)
        elif protected and isinstance(item, str) and item:
            values.add(item)
    return values


def _contains_credentials(value: object, credentials: set[str]) -> bool:
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, Mapping):
            if any(_sensitive_name(key) for key in item):
                return True
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list | tuple):
            pending.extend(item)
        elif isinstance(item, str):
            try:
                item.encode("utf-8")
            except UnicodeEncodeError:
                return True
            if any(secret in item for secret in credentials):
                return True
    return False


def safe_validation_details(errors: list[dict[str, Any]], body: object) -> list[dict[str, Any]]:
    """Retain locations/types/messages and safe inputs; never expose ctx/internals."""
    credentials = _credential_values(body)
    for error in errors:
        protected = any(_sensitive_name(part) for part in error.get("loc", ()))
        credentials.update(_credential_values(error.get("input"), sensitive=protected))
    result = []
    for error in errors:
        location = error.get("loc", ())
        protected = any(_sensitive_name(part) for part in location)
        unsafe_input = protected or _contains_credentials(error.get("input"), credentials)
        message = error.get("msg", "Invalid request value.")
        if unsafe_input or _contains_credentials(message, credentials):
            message = (
                "Password does not satisfy the required policy."
                if any("password" in str(part).casefold() for part in location)
                else "Sensitive credentials are invalid."
            )
        safe_location = tuple(
            "[REDACTED]" if _contains_credentials(part, credentials) else part for part in location
        )
        error_type = error.get("type", "validation_error")
        if _contains_credentials(error_type, credentials):
            error_type = "validation_error"
        detail = {"type": error_type, "loc": safe_location, "msg": message}
        if "input" in error and not unsafe_input:
            detail["input"] = error["input"]
        result.append(detail)
    return result
