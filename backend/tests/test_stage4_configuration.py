"""Production configuration errors must reject credentials without disclosing them."""

from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize("environment", ["production", "staging"])
@pytest.mark.parametrize(
    "database",
    [
        "",
        "invalid",
        "sqlite:///local.db",
        "postgresql+psycopg://user@localhost/db",
        "postgresql+psycopg://user:postgres@localhost/db",
        "postgresql+psycopg://user:password@localhost/db",
        "postgresql+psycopg://user:replace-with-a-long-secret@localhost/db",
        "postgresql+psycopg://user:AAAAAAAAAAAAAAAAAAAA@localhost/db",
        "postgresql+psycopg://user:secure-1234567890@localhost/db?password=postgres",
    ],
)
def test_invalid_database_credentials_are_rejected(environment: str, database: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            app_env=environment,
            database_url=database,
            jwt_secret_key=secrets.token_hex(32),
            traffic_key_secret=secrets.token_hex(32),
        )
    assert error.value.errors()[0]["loc"] == ("database_url",)
    assert all(item.get("input") is None for item in error.value.errors())
    if database:
        assert database not in error.value.json()


@pytest.mark.parametrize("secret", ["", "change-me", "replace-with-a-long-secret", "A" * 64])
def test_invalid_traffic_credentials_are_rejected(secret: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key=secrets.token_hex(32),
            database_url="postgresql+psycopg://user:" + secrets.token_hex(32) + "@localhost/db",
            traffic_key_secret=secret,
            traffic_controls_enabled=False,
        )
    assert error.value.errors()[0]["loc"] == ("traffic_key_secret",)
    assert all(item.get("input") is None for item in error.value.errors())


@pytest.mark.parametrize("field", ["elasticsearch_username", "elasticsearch_password"])
def test_partial_elasticsearch_credentials_are_rejected(field: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, app_env="test", **{field: "unpaired-value"})
    assert all(item.get("input") is None for item in error.value.errors())


def test_production_database_preserves_explicit_tls_configuration() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key=secrets.token_hex(32),
        traffic_key_secret=secrets.token_hex(32),
        database_url="postgresql+psycopg://user:"
        + secrets.token_hex(32)
        + "@db/mediflow?sslmode=verify-full&connect_timeout=5",
    )
    assert "sslmode=verify-full" in settings.database_url
