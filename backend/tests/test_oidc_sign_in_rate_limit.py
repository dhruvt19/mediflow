"""AUD-038 + AUD-009: single sign-on attempts are throttled like password login.

The real middleware and the real route dependency share one SQLite quota store,
exactly as in production. No database or network is needed.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.testclient import TestClient

from app.api.v1.endpoints import auth as auth_endpoints
from app.core.config import Settings
from app.core.exception_handlers import register_exception_handlers
from app.core.traffic import TrafficControls
from app.core.traffic_middleware import TrafficLimitMiddleware
from app.dependencies.auth import (
    get_sign_in_traffic_controls,
    limit_sign_in_attempts,
    require_oidc_enabled,
)

BFF = ("127.0.0.1", 50123)  # The Next.js server's socket address.
EXCHANGE = "/api/v1/auth/oidc/exchange"


def quota(tmp_path: Path, *, limit: int = 2) -> TrafficControls:
    settings = Settings(
        _env_file=None,
        app_env="test",
        traffic_controls_enabled=True,
        traffic_store_path=str(tmp_path / "quota.sqlite"),
        traffic_key_secret="test-key-" * 8,
        jwt_secret_key="test-jwt-" * 8,
        traffic_login_per_minute=limit,
        traffic_trusted_proxies=["127.0.0.1/32", "::1/128"],
    )
    return TrafficControls(settings, initialize=True, clock=lambda: 100)


def sign_in_app(control: TrafficControls | None) -> FastAPI:
    app = FastAPI()
    if control is not None:
        app.add_middleware(TrafficLimitMiddleware, controls=control)
    register_exception_handlers(app)
    app.dependency_overrides[get_sign_in_traffic_controls] = lambda: control

    @app.post("/api/v1/auth/login")
    def login(form: OAuth2PasswordRequestForm = Depends()) -> dict[str, bool]:
        del form
        return {"ok": True}

    @app.post(EXCHANGE, dependencies=[Depends(limit_sign_in_attempts)])
    def exchange() -> dict[str, bool]:
        return {"ok": True}

    return app


def sso(http: TestClient, client_ip: str) -> int:
    response = http.post(EXCHANGE, json={}, headers={"X-Forwarded-For": client_ip})
    if response.status_code == 429:
        assert response.json()["error_code"] == "usage_limit_exceeded"
        assert int(response.headers["Retry-After"]) > 0
    return response.status_code


def password(http: TestClient, client_ip: str) -> int:
    return http.post(
        "/api/v1/auth/login",
        data={"username": f"user-{client_ip}@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": client_ip},
    ).status_code


def test_sso_attempts_use_the_client_login_bucket(tmp_path: Path) -> None:
    with TestClient(sign_in_app(quota(tmp_path)), client=BFF) as http:
        assert [sso(http, "198.51.100.1") for _ in range(3)] == [200, 200, 429]
        # Another browser behind the same BFF keeps its own budget.
        assert sso(http, "198.51.100.2") == 200


def test_password_and_sso_attempts_share_one_budget(tmp_path: Path) -> None:
    with TestClient(sign_in_app(quota(tmp_path)), client=BFF) as http:
        assert password(http, "198.51.100.1") == 200
        assert sso(http, "198.51.100.1") == 200
        assert password(http, "198.51.100.1") == 429
        assert sso(http, "198.51.100.1") == 429


def test_an_untrusted_peer_cannot_choose_its_bucket(tmp_path: Path) -> None:
    with TestClient(sign_in_app(quota(tmp_path)), client=("203.0.113.7", 50000)) as http:
        assert sso(http, "198.51.100.1") == 200
        assert sso(http, "198.51.100.2") == 200
        assert sso(http, "198.51.100.3") == 429  # all charged to 203.0.113.7


def test_without_usage_controls_nothing_is_charged() -> None:
    with TestClient(sign_in_app(None)) as http:
        assert all(sso(http, "198.51.100.1") == 200 for _ in range(5))


def test_the_exchange_route_is_gated_then_throttled() -> None:
    route = next(
        route
        for route in auth_endpoints.router.routes
        if isinstance(route, APIRoute) and route.path.endswith("/oidc/exchange")
    )

    assert route.methods == {"POST"}
    assert [dependency.dependency for dependency in route.dependencies] == [
        require_oidc_enabled,
        limit_sign_in_attempts,
    ]
