"""SEC-006: signing configuration fails safely at the settings boundary."""

from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings


def _secure_production_settings(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "database_url": (
            "postgresql+psycopg://mediflow:synthetic-db-credential@127.0.0.1:9/mediflow"
        ),
        "traffic_key_secret": "synthetic-traffic-key-0123456789abcdef",
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize("environment", ["production", "staging"])
@pytest.mark.parametrize(
    "kind",
    ["missing", "empty", "default", "placeholder", "short", "repetitive", "test_only", "spaces"],
)
def test_production_like_environments_reject_insecure_keys(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, environment: str, kind: str
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    generated = secrets.token_urlsafe(64)
    keys = {
        "empty": "",
        "default": Settings.model_fields["jwt_secret_key"].default,
        "placeholder": "replace-me-" + generated,
        "short": secrets.token_hex(4),
        "repetitive": "A" * 80,
        "test_only": "test-only-" + generated,
        "spaces": " " + generated,
    }
    supplied = {} if kind == "missing" else {"jwt_secret_key": keys[kind]}
    with pytest.raises(ValidationError) as raised:
        Settings(_env_file=None, app_env=environment, **supplied)
    key = supplied.get("jwt_secret_key", Settings.model_fields["jwt_secret_key"].default)
    error = raised.value
    representations = (str(error), repr(error), error.json(), repr(error.errors()), caplog.text)
    redacted = not key or all(key not in text for text in representations)
    assert redacted, "Signing material must not appear in configuration diagnostics"
    assert all(item.get("input") is None for item in error.errors())


@pytest.mark.parametrize("environment", ["production", "staging"])
@pytest.mark.parametrize("algorithm", ["HS256", "HS384", "HS512"])
def test_explicit_generated_signing_configuration_is_accepted(
    environment: str, algorithm: str
) -> None:
    key = secrets.token_urlsafe(64)
    settings = Settings(
        _env_file=None,
        app_env=environment,
        jwt_algorithm=algorithm,
        **_secure_production_settings(jwt_secret_key=key),
    )
    assert settings.jwt_algorithm == algorithm
    assert settings.jwt_secret_key == key
    hidden = key not in repr(settings)
    assert hidden, "Settings repr must exclude signing material"


@pytest.mark.parametrize("environment", ["development", "test"])
def test_existing_nonproduction_default_remains_supported(
    monkeypatch: pytest.MonkeyPatch, environment: str
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    settings = Settings(_env_file=None, app_env=environment)
    assert settings.app_env.value == environment


@pytest.mark.parametrize("algorithm,minimum", [("HS256", 32), ("HS384", 48), ("HS512", 64)])
def test_production_enforces_algorithm_specific_minimum_bytes(algorithm: str, minimum: int) -> None:
    key = secrets.token_urlsafe(64)[: minimum - 1]
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", jwt_secret_key=key, jwt_algorithm=algorithm)


@pytest.mark.parametrize("algorithm", ["none", "RS256", "HS1024", "", "hs256"])
def test_unsupported_algorithm_is_rejected_without_exposing_key(algorithm: str) -> None:
    key = secrets.token_urlsafe(64)
    with pytest.raises(ValidationError) as raised:
        Settings(_env_file=None, app_env="production", jwt_secret_key=key, jwt_algorithm=algorithm)
    redacted = all(
        key not in text
        for text in (str(raised.value), raised.value.json(), repr(raised.value.errors()))
    )
    assert redacted, "Signing material must not appear in configuration diagnostics"


def test_production_rejects_placeholder_database_and_traffic_secrets() -> None:
    key = secrets.token_urlsafe(64)
    with pytest.raises(ValidationError) as database_error:
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key=key,
            database_url="postgresql+psycopg://mediflow:change-me@127.0.0.1:9/mediflow",
            traffic_key_secret="synthetic-traffic-key-0123456789abcdef",
        )
    assert "change-me" not in database_error.value.json()
    with pytest.raises(ValidationError) as traffic_error:
        Settings(
            _env_file=None,
            app_env="staging",
            jwt_secret_key=key,
            database_url="postgresql+psycopg://mediflow:synthetic-db-credential@127.0.0.1:9/mediflow",
            traffic_key_secret="placeholder-traffic-secret-value",
        )
    assert "placeholder-traffic-secret-value" not in traffic_error.value.json()


def test_invalid_configuration_is_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    errors = []
    for _ in range(2):
        with pytest.raises(ValidationError) as raised:
            Settings(_env_file=None, app_env="production")
        errors.append(raised.value.json())
    assert errors[0] == errors[1]


def test_application_factory_rejects_insecure_production_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.main import create_app

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-" + secrets.token_urlsafe(64))
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError):
            create_app()
    finally:
        get_settings.cache_clear()


# --- AUD-025: no silent fail-open when APP_ENV is unset ----------------------


def test_unset_app_env_refuses_the_default_signing_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as raised:
        Settings(_env_file=None)
    assert "app_env" in str(raised.value)
    assert "insecure-development-only-secret" not in str(raised.value)


def test_unset_app_env_with_a_configured_secret_still_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    settings = Settings(_env_file=None, jwt_secret_key=secrets.token_urlsafe(48))
    assert settings.app_env.value == "development"


@pytest.mark.parametrize("environment", ["development", "test"])
def test_an_explicit_development_environment_keeps_the_synthetic_default(
    monkeypatch: pytest.MonkeyPatch, environment: str
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("APP_ENV", environment)
    assert Settings(_env_file=None).app_env.value == environment


def test_provider_key_never_appears_in_settings_repr() -> None:
    settings = Settings(_env_file=None, app_env="test", llm_api_key="synthetic-provider-key-123")
    assert "synthetic-provider-key-123" not in repr(settings)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://localhost:3000", ["http://localhost:3000"]),
        (
            "http://localhost:3000, http://127.0.0.1:3000",
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        ),
        (
            '["http://localhost:3000","http://127.0.0.1:3000"]',
            ["http://localhost:3000", "http://127.0.0.1:3000"],
        ),
        ("https://mediflow.example.org", ["https://mediflow.example.org"]),
    ],
)
def test_cors_origins_accept_comma_and_json_lists(raw: str, expected: list[str]) -> None:
    assert (
        Settings(_env_file=None, app_env="test", backend_cors_origins=raw).backend_cors_origins
        == expected
    )


@pytest.mark.parametrize(
    "raw",
    [
        "*",
        "http://localhost:3000/",
        "localhost:3000",
        "http://*.example.org",
        "ftp://x.org",
        '["*"]',
    ],
)
def test_cors_origins_reject_wildcards_and_malformed_values(raw: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="test", backend_cors_origins=raw)
