"""Timeout scoping: production default vs evaluation run.

The production client and the evaluation client deliberately carry different
transport bounds. These tests assert that separation and that neither value can
silently migrate into the other.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.evaluation.live_llm import create_opt_in_llm_client
from app.llm.client import OpenAICompatibleLlmClient, create_llm_client

PRODUCTION_TIMEOUT_SECONDS = 30.0
EVALUATION_TIMEOUT_SECONDS = 90.0


def _live_settings(**overrides: object) -> Settings:
    """A settings instance that passes the live opt-in checks and reaches the
    real HTTP client rather than the test-environment fake."""

    return Settings(
        app_env="development",
        llm_live_tests=True,
        llm_api_key="placeholder-not-a-real-key",
        **overrides,  # type: ignore[arg-type]
    )


# --- Test A: production default ------------------------------------------------


def test_a_production_default_timeout_is_thirty_seconds() -> None:
    assert Settings().llm_timeout_seconds == PRODUCTION_TIMEOUT_SECONDS


# --- Test B: evaluation override ----------------------------------------------


def test_b_evaluation_timeout_is_ninety_seconds() -> None:
    assert Settings().evaluation_llm_timeout_seconds == EVALUATION_TIMEOUT_SECONDS


# --- Test C: isolation --------------------------------------------------------


def test_c_evaluation_configuration_does_not_mutate_the_production_default() -> None:
    settings = _live_settings()
    assert settings.llm_timeout_seconds == PRODUCTION_TIMEOUT_SECONDS
    client = create_opt_in_llm_client(settings)
    assert client.timeout_seconds == EVALUATION_TIMEOUT_SECONDS
    # Reading and using the evaluation value must not move the production one.
    assert settings.llm_timeout_seconds == PRODUCTION_TIMEOUT_SECONDS
    assert settings.evaluation_llm_timeout_seconds == EVALUATION_TIMEOUT_SECONDS


def test_c2_production_client_never_observes_the_evaluation_timeout() -> None:
    settings = _live_settings()
    production = create_llm_client(settings)
    assert production.timeout_seconds == PRODUCTION_TIMEOUT_SECONDS
    assert production.timeout_seconds != settings.evaluation_llm_timeout_seconds


# --- Test D: client propagation ----------------------------------------------


def test_d_evaluation_timeout_reaches_the_llm_client() -> None:
    settings = _live_settings()
    client = create_opt_in_llm_client(settings)
    assert isinstance(client, OpenAICompatibleLlmClient)
    assert client.timeout_seconds == EVALUATION_TIMEOUT_SECONDS


def test_d2_explicit_override_wins_over_the_evaluation_default() -> None:
    """Dependency injection: a caller may pin a bound explicitly."""

    settings = _live_settings()
    client = create_opt_in_llm_client(settings, timeout_seconds=120.0)
    assert client.timeout_seconds == 120.0


# --- Test E: default behavior -------------------------------------------------


def test_e_callers_without_an_evaluation_timeout_keep_thirty_seconds() -> None:
    settings = _live_settings()
    assert create_llm_client(settings).timeout_seconds == PRODUCTION_TIMEOUT_SECONDS
    direct = OpenAICompatibleLlmClient(
        base_url="https://example.invalid/v1",
        api_key="k",
        model="m",
        timeout_seconds=settings.llm_timeout_seconds,
    )
    assert direct.timeout_seconds == PRODUCTION_TIMEOUT_SECONDS


def test_e2_latency_probe_pins_the_production_bound() -> None:
    """The probe measures the production default, not the evaluation bound."""

    settings = _live_settings()
    client = create_opt_in_llm_client(settings, timeout_seconds=settings.llm_timeout_seconds)
    assert client.timeout_seconds == PRODUCTION_TIMEOUT_SECONDS


# --- Test F: invalid configuration --------------------------------------------


@pytest.mark.parametrize("field", ["llm_timeout_seconds", "evaluation_llm_timeout_seconds"])
@pytest.mark.parametrize("value", [0, 0.0, -1, -0.5])
def test_f_zero_and_negative_timeouts_are_rejected(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: value})


@pytest.mark.parametrize("field", ["llm_timeout_seconds", "evaluation_llm_timeout_seconds"])
def test_f_non_numeric_timeout_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**{field: "not-a-number"})


@pytest.mark.parametrize("field", ["llm_timeout_seconds", "evaluation_llm_timeout_seconds"])
def test_f_valid_fractional_timeout_is_accepted(field: str) -> None:
    assert Settings(**{field: 12.5}).model_dump()[field] == 12.5
