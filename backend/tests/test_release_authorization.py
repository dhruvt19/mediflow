"""Verify signed approval cannot authorize changed source, account, data or ceilings."""

import base64
from dataclasses import asdict

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from phase12_e2e.release_authorization import (
    PREVIOUS_APPROVAL_NONCE,
    RELEASE_MODEL,
    SUPPLEMENTAL_CARRY,
    ReleaseAuthorizationRejected,
    canonical_payload,
    verify_authorization,
)
from phase12_e2e.release_budget import ReleaseLimits


def approval() -> tuple[dict[str, object], bytes]:
    """Generate a test-only signature; no real owner or provider approval is created."""
    payload = {
        "schema": 1,
        "owner": "dhruvt19",
        "repository": "dhruvt19/mediflow",
        "head_sha": "a" * 40,
        "ci_run_id": 1,
        "account_fingerprint": "b" * 64,
        "dataset_sha256": "c" * 64,
        "configuration_sha256": "d" * 64,
        "owner_decision_sha256": "e" * 64,
        "nonce": "f" * 32,
        "issued_at": 100,
        "expires_at": 200,
        "limits": asdict(ReleaseLimits(model=RELEASE_MODEL)),
    }
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    signature = base64.b64encode(private.sign(canonical_payload(payload))).decode()
    return {"payload": payload, "signature": signature}, public


def test_valid_test_receipt_verifies_only_for_its_exact_context() -> None:
    envelope, public = approval()
    result = verify_authorization(
        envelope,
        public,
        expected_head="a" * 40,
        expected_account="b" * 64,
        dataset_sha256="c" * 64,
        configuration_sha256="d" * 64,
        now=150,
    )
    assert result == envelope["payload"]
    for context in (
        {"expected_head": "f" * 40},
        {"expected_account": "f" * 64},
        {"dataset_sha256": "f" * 64},
        {"configuration_sha256": "f" * 64},
        {"now": 200},
        {"now": 99},
    ):
        with pytest.raises(ReleaseAuthorizationRejected):
            verify_authorization(
                envelope, public, **{"expected_head": "a" * 40, "now": 150, **context}
            )


@pytest.mark.parametrize(
    "field,value", [("head_sha", "f" * 40), ("limits", {}), ("owner", "other")]
)
def test_receipt_tampering_does_not_verify(field: str, value: object) -> None:
    envelope, public = approval()
    envelope["payload"][field] = value
    with pytest.raises(ReleaseAuthorizationRejected):
        verify_authorization(envelope, public, expected_head="a" * 40, now=150)


def test_different_signing_key_cannot_approve_the_release() -> None:
    envelope, _ = approval()
    _, wrong_public = approval()
    with pytest.raises(ReleaseAuthorizationRejected):
        verify_authorization(envelope, wrong_public, expected_head="a" * 40, now=150)


def test_larger_limit_requires_a_separately_signed_explicit_amendment() -> None:
    envelope, _ = approval()
    payload = envelope["payload"]
    payload["limits"] = asdict(ReleaseLimits(model=RELEASE_MODEL, attempts=90))
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    envelope["signature"] = base64.b64encode(private.sign(canonical_payload(payload))).decode()
    with pytest.raises(ReleaseAuthorizationRejected):
        verify_authorization(envelope, public, expected_head="a" * 40, now=150)
    payload["amendment"] = {
        "kind": "supplemental-window-cumulative-90",
        "owner_approval_sha256": "a" * 64,
        "carry_forward": dict(SUPPLEMENTAL_CARRY),
        "previous_nonce": PREVIOUS_APPROVAL_NONCE,
        "dataset_version": "1.5.0",
    }
    envelope["signature"] = base64.b64encode(private.sign(canonical_payload(payload))).decode()
    result = verify_authorization(envelope, public, expected_head="a" * 40, now=150)
    assert result["limits"]["attempts"] == 90
