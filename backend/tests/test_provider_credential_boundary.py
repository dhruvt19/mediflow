"""Public metadata checks do not require exposing a credential to evaluation code."""

import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    "key,value,expected",
    [
        ("", "ordinary public metadata", False),
        ("synthetic-secret", "ordinary public metadata", False),
        ("synthetic-secret", "https://example.invalid/synthetic-secret", True),
        ("synthetic-secret", '{"model":"synthetic-secret"}', True),
        ("synthetic-secret", "synthetic-secre", False),
    ],
)
def test_metadata_credential_boundary(key, value, expected):
    settings = Settings(_env_file=None, app_env="test", llm_api_key=key)
    assert settings.contains_provider_credential(value) is expected
