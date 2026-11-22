"""Exact-source signed owner authorization; signatures never replace actual evaluations."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import time
from dataclasses import asdict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from phase12_e2e.release_limits import ReleaseLimits

RELEASE_MODEL = "openai/gpt-oss-120b"
RELEASE_OWNER = "dhruvt19"
RELEASE_REPOSITORY = "dhruvt19/mediflow"
SUPPLEMENTAL_CARRY = {"attempts": 18, "reserved_tokens": 226912, "reserved_microusd": 67223}
PREVIOUS_APPROVAL_NONCE = "13086fdea36609f5f77335367d05d4db"


def limits_from_approval(payload: dict[str, object]) -> ReleaseLimits:
    """The larger cap is available only with the separately signed explicit amendment."""
    amendment = payload.get("amendment")
    if amendment is None:
        return ReleaseLimits(model=RELEASE_MODEL)
    if (
        not isinstance(amendment, dict)
        or set(amendment)
        != {"kind", "owner_approval_sha256", "carry_forward", "previous_nonce", "dataset_version"}
        or amendment["kind"] != "supplemental-window-cumulative-90"
        or amendment["carry_forward"] != SUPPLEMENTAL_CARRY
        or amendment["previous_nonce"] != PREVIOUS_APPROVAL_NONCE
        or amendment["dataset_version"] != "1.5.0"
        or not re.fullmatch("[0-9a-f]{64}", str(amendment["owner_approval_sha256"]))
    ):
        raise ReleaseAuthorizationRejected("An exact separately approved amendment is required")
    return ReleaseLimits(model=RELEASE_MODEL, attempts=90)


class ReleaseAuthorizationRejected(ValueError):
    """Absent, altered, replayed or unrelated approval must block before dispatch."""


def canonical_payload(payload: dict[str, object]) -> bytes:
    """Canonical representation used by both the private signer and public verifier."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def account_fingerprint(account_id: str, credential: str) -> str:
    """Bind the designated account and credential without publishing either value."""
    return hashlib.sha256((account_id + "\0" + credential).encode()).hexdigest()


def verify_authorization(
    envelope: dict[str, object],
    public_key_pem: bytes,
    *,
    expected_head: str,
    expected_account: str | None = None,
    dataset_sha256: str | None = None,
    configuration_sha256: str | None = None,
    now: float | None = None,
) -> dict[str, object]:
    """Check owner/source/account/data/limits/expiry before any provider setup."""
    payload = envelope.get("payload")
    signature = envelope.get("signature")
    if not isinstance(payload, dict) or not isinstance(signature, str):
        raise ReleaseAuthorizationRejected("A signed release authorization is required")
    try:
        key = serialization.load_pem_public_key(public_key_pem)
        if not isinstance(key, Ed25519PublicKey):
            raise ReleaseAuthorizationRejected("The reviewed Ed25519 public key is required")
        key.verify(base64.b64decode(signature, validate=True), canonical_payload(payload))
    except (ValueError, TypeError, InvalidSignature) as error:
        raise ReleaseAuthorizationRejected("Release signature validation failed") from error
    required = {
        "schema",
        "owner",
        "repository",
        "head_sha",
        "ci_run_id",
        "account_fingerprint",
        "dataset_sha256",
        "configuration_sha256",
        "owner_decision_sha256",
        "nonce",
        "issued_at",
        "expires_at",
        "limits",
    }
    if set(payload) not in (required, required | {"amendment"}):
        raise ReleaseAuthorizationRejected("Release approval fields are incomplete or unknown")
    hashes = (
        "account_fingerprint",
        "dataset_sha256",
        "configuration_sha256",
        "owner_decision_sha256",
    )
    if (
        type(payload["schema"]) is not int
        or payload["schema"] != 1
        or payload["owner"] != RELEASE_OWNER
        or payload["repository"] != RELEASE_REPOSITORY
        or not re.fullmatch("[0-9a-f]{40}", expected_head)
        or payload["head_sha"] != expected_head
        or not all(re.fullmatch("[0-9a-f]{64}", str(payload[name])) for name in hashes)
        or not re.fullmatch("[0-9a-f]{32}", str(payload["nonce"]))
        or type(payload["ci_run_id"]) is not int
        or payload["ci_run_id"] <= 0
        or payload["limits"] != asdict(limits_from_approval(payload))
    ):
        raise ReleaseAuthorizationRejected("Release identity or fixed limits do not match")
    for expected, field in (
        (expected_account, "account_fingerprint"),
        (dataset_sha256, "dataset_sha256"),
        (configuration_sha256, "configuration_sha256"),
    ):
        if expected is not None and payload[field] != expected:
            raise ReleaseAuthorizationRejected("Release account or source artifacts changed")
    issued, expires = payload["issued_at"], payload["expires_at"]
    timestamp = time.time() if now is None else now
    if (
        type(issued) is not int
        or type(expires) is not int
        or not 0 < expires - issued <= 3600
        or not issued <= timestamp < expires
    ):
        raise ReleaseAuthorizationRejected("Release authorization is expired or not yet valid")
    return payload
