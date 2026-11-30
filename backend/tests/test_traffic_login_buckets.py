"""AUD-009: login throttling per client and per account behind a trusted BFF.

The Next.js BFF relays every browser login, so without proxy trust the API
sees one socket address for everyone. These tests drive the real middleware
with an actual SQLite quota store and the same form parser FastAPI uses.
No database or network is needed.
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exception_handlers import register_exception_handlers
from app.core.traffic import TrafficControls
from app.core.traffic_middleware import (
    LOGIN_ACCOUNT_SCAN_BYTES,
    TrafficLimitMiddleware,
    client_address,
    login_account,
)
from app.models.enums import UserRole
from app.security.jwt import create_access_token

BFF = ("127.0.0.1", 50123)  # The Next.js server's socket address.
TRUSTED = ["127.0.0.1/32", "::1/128"]


def quota(tmp_path: Path, *, limit: int = 2, trusted: list[str] | None = None) -> TrafficControls:
    settings = Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite"),
        traffic_key_secret="test-key-" * 8,
        jwt_secret_key="test-jwt-" * 8,
        traffic_login_per_minute=limit,
        traffic_trusted_proxies=TRUSTED if trusted is None else trusted,
    )
    return TrafficControls(settings, initialize=True, clock=lambda: 100)


def login_app(control: TrafficControls) -> tuple[FastAPI, list[tuple[str, str]]]:
    app = FastAPI()
    app.add_middleware(TrafficLimitMiddleware, controls=control)
    register_exception_handlers(app)
    seen: list[tuple[str, str]] = []

    @app.post("/api/v1/auth/login")
    def login(form: OAuth2PasswordRequestForm = Depends()):
        seen.append((form.username, form.password))
        return {"ok": True}

    return app, seen


def attempt(http: TestClient, username: str | None, *, client_ip: str | None = None):
    headers = {"X-Forwarded-For": client_ip} if client_ip else {}
    data = {"password": "wrong-password"}
    if username is not None:
        data["username"] = username
    return http.post("/api/v1/auth/login", data=data, headers=headers)


def test_one_clients_failures_do_not_throttle_another_client(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        for _ in range(2):
            assert attempt(http, "alice@example.com", client_ip="198.51.100.1").status_code == 200
        blocked = attempt(http, "carol@example.com", client_ip="198.51.100.1")
        assert blocked.status_code == 429 and blocked.json()["error_code"] == "usage_limit_exceeded"
        assert int(blocked.headers["Retry-After"]) > 0
        # A different browser behind the same BFF keeps its own budget.
        assert attempt(http, "bob@example.com", client_ip="198.51.100.2").status_code == 200


def test_account_bucket_limits_guesses_spread_across_addresses(tmp_path: Path) -> None:
    app, seen = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        assert attempt(http, "victim@example.com", client_ip="198.51.100.1").status_code == 200
        assert attempt(http, "victim@example.com", client_ip="198.51.100.2").status_code == 200
        assert attempt(http, "victim@example.com", client_ip="198.51.100.3").status_code == 429
        # Only the targeted account is throttled, even from the same address.
        assert attempt(http, "other@example.com", client_ip="198.51.100.3").status_code == 200
    assert [name for name, _ in seen] == [
        "victim@example.com",
        "victim@example.com",
        "other@example.com",
    ]


def test_account_bucket_matches_the_case_insensitive_account_lookup(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        assert attempt(http, "Victim@Example.com", client_ip="198.51.100.1").status_code == 200
        assert attempt(http, " victim@example.com ", client_ip="198.51.100.2").status_code == 200
        assert attempt(http, "VICTIM@EXAMPLE.COM", client_ip="198.51.100.3").status_code == 429


def test_repeated_username_fields_charge_the_value_the_endpoint_uses(tmp_path: Path) -> None:
    app, seen = login_app(quota(tmp_path, limit=1))
    with TestClient(app, client=BFF) as http:
        for index, body in enumerate(
            [
                "username=decoy-1&username=victim&password=x",
                "username=decoy-2;username=victim2&password=x",
            ]
        ):
            response = http.post(
                "/api/v1/auth/login",
                content=body,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "X-Forwarded-For": f"198.51.100.{10 + index}",
                },
            )
            assert response.status_code == 200
        used = {name for name, _ in seen}
        assert "victim" in used
        for index, name in enumerate(sorted(used)):
            # The account the endpoint authenticated is the one that was charged.
            again = attempt(http, name, client_ip=f"198.51.100.{20 + index}")
            assert again.status_code == 429, name


def test_body_is_replayed_unchanged_for_form_and_multipart_logins(tmp_path: Path) -> None:
    app, seen = login_app(quota(tmp_path, limit=5))
    with TestClient(app, client=BFF) as http:
        password = "pa ss&w=rd+%é"
        assert (
            http.post(
                "/api/v1/auth/login",
                data={"username": "form@example.com", "password": password},
                headers={"X-Forwarded-For": "198.51.100.1"},
            ).status_code
            == 200
        )
        assert (
            http.post(
                "/api/v1/auth/login",
                data={"username": "multipart@example.com", "password": password},
                files={"unused": ("unused.txt", b"synthetic", "text/plain")},
                headers={"X-Forwarded-For": "198.51.100.2"},
            ).status_code
            == 200
        )
    assert seen == [("form@example.com", password), ("multipart@example.com", password)]


def test_multipart_logins_are_charged_to_their_account(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path, limit=1))
    with TestClient(app, client=BFF) as http:
        response = http.post(
            "/api/v1/auth/login",
            data={"username": "victim@example.com", "password": "x"},
            files={"unused": ("unused.txt", b"synthetic", "text/plain")},
            headers={"X-Forwarded-For": "198.51.100.1"},
        )
        assert response.status_code == 200
        assert attempt(http, "victim@example.com", client_ip="198.51.100.2").status_code == 429


@pytest.mark.parametrize(
    "unreadable",
    [
        {"json": {"username": "victim@example.com", "password": "x"}},
        {"data": {"password": "no-username"}},
        {"data": {"username": "   ", "password": "blank-username"}},
        {"data": {"username": "victim@example.com", "password": "p" * LOGIN_ACCOUNT_SCAN_BYTES}},
    ],
)
def test_unreadable_login_bodies_share_one_bucket(tmp_path: Path, unreadable: dict) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        for index in range(2):
            response = http.post(
                "/api/v1/auth/login",
                headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
                **unreadable,
            )
            assert response.status_code != 429
        third = http.post(
            "/api/v1/auth/login", headers={"X-Forwarded-For": "198.51.100.3"}, **unreadable
        )
        assert third.status_code == 429
        # Readable logins never share that bucket.
        assert attempt(http, "victim@example.com", client_ip="198.51.100.4").status_code == 200


def test_untrusted_peer_cannot_choose_its_client_bucket(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=("203.0.113.7", 50000)) as http:
        assert attempt(http, "a@example.com", client_ip="198.51.100.1").status_code == 200
        assert attempt(http, "b@example.com", client_ip="198.51.100.2").status_code == 200
        assert attempt(http, "c@example.com", client_ip="198.51.100.3").status_code == 429


def test_entries_a_client_prepends_are_not_trusted(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        for spoofed in ("192.0.2.1", "192.0.2.2"):
            chain = f"{spoofed}, 198.51.100.9"
            assert attempt(http, f"{spoofed}@example.com", client_ip=chain).status_code == 200
        assert attempt(
            http, "new@example.com", client_ip="192.0.2.3, 198.51.100.9"
        ).status_code == (429)


def test_without_trusted_proxies_the_bff_address_is_shared_as_before(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path, trusted=[]))
    with TestClient(app, client=BFF) as http:
        assert attempt(http, "a@example.com", client_ip="198.51.100.1").status_code == 200
        assert attempt(http, "b@example.com", client_ip="198.51.100.2").status_code == 200
        assert attempt(http, "c@example.com", client_ip="198.51.100.3").status_code == 429


def test_repeated_forwarded_for_header_lines_form_one_chain(tmp_path: Path) -> None:
    app, _ = login_app(quota(tmp_path))
    with TestClient(app, client=BFF) as http:
        for spoofed in ("192.0.2.1", "192.0.2.2", "192.0.2.3"):
            headers = [("X-Forwarded-For", spoofed), ("X-Forwarded-For", "198.51.100.9")]
            response = http.post(
                "/api/v1/auth/login",
                data={"username": f"{spoofed}@example.com", "password": "x"},
                headers=headers,
            )
            expected = 429 if spoofed.endswith(".3") else 200
            assert response.status_code == expected


def test_valid_bearer_token_cannot_bypass_the_login_buckets(tmp_path: Path) -> None:
    control = quota(tmp_path)
    app, _ = login_app(control)
    token = create_access_token(
        user_id=uuid.uuid4(), role=UserRole.ADMIN, settings=control.settings
    )
    with TestClient(app, client=BFF) as http:
        for index in range(3):
            response = http.post(
                "/api/v1/auth/login",
                data={"username": f"user{index}@example.com", "password": "x"},
                headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": "198.51.100.1"},
            )
            assert response.status_code == (429 if index == 2 else 200)


def test_usernames_are_stored_only_as_keyed_identities(tmp_path: Path) -> None:
    control = quota(tmp_path)
    app, _ = login_app(control)
    with TestClient(app, client=BFF) as http:
        attempt(http, "SECRET-user@example.com", client_ip="198.51.100.77")
    with sqlite3.connect(control.path) as db:
        text = str(db.execute("SELECT * FROM counters").fetchall())
    assert "SECRET" not in text.upper() and "198.51.100.77" not in text
    assert len(db_rows(control)) == 2  # one client bucket, one account bucket


def db_rows(control: TrafficControls) -> list[tuple]:
    with sqlite3.connect(control.path) as db:
        return db.execute("SELECT key, used FROM counters").fetchall()


@pytest.mark.parametrize(
    ("peer", "forwarded", "trusted", "expected"),
    [
        ("::ffff:127.0.0.1", "198.51.100.9", ["127.0.0.1/32"], "198.51.100.9"),
        ("127.0.0.1", "::ffff:198.51.100.9", ["127.0.0.1/32"], "198.51.100.9"),
        ("127.0.0.1", "::1", ["127.0.0.1/32"], "::1"),
        ("127.0.0.1", "::ffff:127.0.0.1", ["127.0.0.1/32"], "127.0.0.1"),
        ("127.0.0.1", "", ["127.0.0.1/32"], "127.0.0.1"),
        ("127.0.0.1", "198.51.100.9,", ["127.0.0.1/32"], "127.0.0.1"),
        ("127.0.0.1", ",".join(["198.51.100.9"] * 21), ["127.0.0.1/32"], "127.0.0.1"),
        ("127.0.0.1", "198.51.100.9", ["not-a-network"], "127.0.0.1"),
        ("10.0.0.5", "198.51.100.9", ["127.0.0.1/32"], "10.0.0.5"),
    ],
)
def test_client_address_rules(peer: str, forwarded: str, trusted: list[str], expected: str) -> None:
    assert client_address(peer, forwarded, trusted) == expected


@pytest.mark.parametrize(
    ("username", "expected"),
    [
        ("Victim@Example.com", "victim@example.com"),
        ("  padded@example.com\t", "padded@example.com"),
        ("", "?"),
        ("   ", "?"),
        (None, "?"),
        (b"bytes", "?"),
    ],
)
def test_login_account_key(username: object, expected: str) -> None:
    assert login_account(username) == expected
