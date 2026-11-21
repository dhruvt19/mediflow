"""Evaluation thresholds loaded from the versioned config artifact.

Configuration ownership
-----------------------
``MetricContract`` is the **single source of truth** for metric identity,
aggregation, direction and sample-size semantics. This module owns only
*acceptance*: which metrics gate a run, and against what bounds. It validates
every entry against its contract and refuses to load on any disagreement, so a
configuration edit cannot silently change evaluation semantics.

Lifecycle::

    raw configuration -> parse -> validate -> normalize -> freeze -> runner

Validation happens in :func:`load_configuration`, before any evaluation work,
and an invalid file fails the run with an actionable error rather than warning
and continuing.

Operational switches (live evaluation, output directory) live on
``app.core.config.Settings``. Metric thresholds live here because they are
versioned with the evaluation dataset, not with the deployment environment.
"""

from __future__ import annotations

import json
from math import isnan
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.evaluation.errors import EvaluationConfigurationError
from app.evaluation.metric_contract import (
    METRIC_CONTRACTS,
    MetricAggregation,
    MetricContract,
    contract_for,
)
from app.evaluation.paths import configuration_path
from app.evaluation.taxonomy import MetricDirection
from app.evaluation.version import EVALUATOR_VERSION

__all__ = [
    "EvaluationConfiguration",
    "MetricThreshold",
    "contracts_for_config_key",
    "load_configuration",
]


class MetricThreshold(BaseModel):
    """Acceptance rule for one metric.

    ``required`` metrics can fail a run. Provisional metrics are reported and
    compared but never gate a run.

    There is no ``aggregate`` field: aggregation is owned by ``MetricContract``
    and duplicating it here is how the two silently disagree. Bounds are
    interpreted by name — ``minimum`` is a lower bound, ``maximum`` an upper
    bound — and both are validated against the metric's contract range.
    """

    model_config = ConfigDict(extra="forbid")

    direction: MetricDirection
    minimum: float | None = None
    maximum: float | None = None
    maximum_regression: float | None = None
    required: bool = False
    provisional: bool = False
    rationale: str = Field(min_length=20)

    @field_validator("rationale")
    @classmethod
    def _rationale_present(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("threshold rationale is required")
        return value.strip()

    @model_validator(mode="after")
    def _bounds_are_coherent(self) -> MetricThreshold:
        for field_name in ("minimum", "maximum", "maximum_regression"):
            value = getattr(self, field_name)
            if value is not None and isnan(value):
                raise ValueError(f"{field_name} must not be NaN")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError(f"minimum {self.minimum} is greater than maximum {self.maximum}")
        if self.maximum_regression is not None and self.maximum_regression < 0:
            raise ValueError("maximum_regression must not be negative")
        if self.required and not self._has_bound():
            raise ValueError(
                "required is true but no minimum, maximum or maximum_regression "
                "is set; such a threshold could never fail and is silently unused"
            )
        if self.required and self.provisional:
            raise ValueError("a metric cannot be both required and provisional")
        return self

    def _has_bound(self) -> bool:
        return any(
            getattr(self, name) is not None for name in ("minimum", "maximum", "maximum_regression")
        )


def contracts_for_config_key(key: str) -> tuple[MetricContract, ...]:
    """Every contract governed by one threshold-configuration key.

    A key may legitimately govern more than one metric when the contracts say
    so explicitly (the four retrieval strategies share one threshold entry).
    """

    return tuple(contract for contract in METRIC_CONTRACTS.values() if contract.config_key == key)


class EvaluationConfiguration(BaseModel):
    """Thresholds and evaluator selection for one evaluation definition."""

    model_config = ConfigDict(extra="forbid")

    evaluator_version: str
    k: int = Field(default=5, ge=1, le=20)
    semantic_judge_enabled: bool = False
    strict_informational: bool = False
    metrics: dict[str, MetricThreshold]

    def threshold_for(self, metric_name: str) -> MetricThreshold | None:
        """The acceptance rule for a metric, resolved through its contract.

        Resolution is by ``MetricContract.config_key``, never by stripping a
        name suffix. A metric with no contract has no threshold: configuring one
        is rejected at load time, so nothing can silently govern a metric the
        contract does not know.
        """

        contract = contract_for(metric_name)
        if contract is None:
            return None
        return self.metrics.get(contract.config_key)


def load_configuration(path: Path | None = None) -> EvaluationConfiguration:
    """Load, validate and freeze the evaluation configuration.

    Raises :class:`EvaluationConfigurationError` with an actionable message on
    any problem. Nothing is warned about and continued past.
    """

    config_path = path or configuration_path()
    if not config_path.is_file():
        raise EvaluationConfigurationError(f"Evaluation config not found: {config_path.name}")
    payload = _read_json_object(config_path)
    try:
        config = EvaluationConfiguration.model_validate(payload)
    except EvaluationConfigurationError:
        raise
    except Exception as exc:
        raise EvaluationConfigurationError(
            f"Evaluation config {config_path.name} is invalid: {exc}"
        ) from exc
    _validate_version(config)
    _validate_judge(config)
    _validate_metric_entries(config)
    return config


def _read_json_object(path: Path) -> dict[str, object]:
    """Parse the config, rejecting duplicate keys rather than keeping the last."""

    def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
        seen: set[str] = set()
        for key, _value in pairs:
            if key in seen:
                raise EvaluationConfigurationError(
                    f"Evaluation config {path.name} declares '{key}' more than once."
                )
            seen.add(key)
        return dict(pairs)

    try:
        payload = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except EvaluationConfigurationError:
        raise
    except Exception as exc:
        raise EvaluationConfigurationError(
            f"Evaluation config {path.name} is not valid JSON."
        ) from exc
    if not isinstance(payload, dict):
        raise EvaluationConfigurationError(f"Evaluation config {path.name} must be a JSON object.")
    return payload


def _validate_version(config: EvaluationConfiguration) -> None:
    if config.evaluator_version != EVALUATOR_VERSION:
        raise EvaluationConfigurationError(
            f"Evaluation config evaluator_version is {config.evaluator_version!r} "
            f"but this evaluator is {EVALUATOR_VERSION!r}. Metric definitions may "
            "have changed; refusing to evaluate against a mismatched contract."
        )


def _validate_judge(config: EvaluationConfiguration) -> None:
    if config.semantic_judge_enabled:
        raise EvaluationConfigurationError(
            "semantic_judge_enabled is true but no supplementary judge is "
            "configured. Refusing to imply an unversioned LLM judge."
        )


def _validate_metric_entries(config: EvaluationConfiguration) -> None:
    for key, threshold in config.metrics.items():
        contracts = contracts_for_config_key(key)
        if not contracts:
            raise EvaluationConfigurationError(
                f"Unknown metric '{key}'. No MetricContract declares this "
                "threshold key. A threshold for a metric the contract does not "
                "know would be silently unused or would govern the wrong metric."
            )
        for contract in contracts:
            _validate_against_contract(key, threshold, contract)


def _validate_against_contract(
    key: str, threshold: MetricThreshold, contract: MetricContract
) -> None:
    if threshold.direction is not contract.direction:
        raise EvaluationConfigurationError(
            f"Metric '{key}' declares direction '{threshold.direction.value}', "
            f"but its MetricContract for '{contract.name}' declares "
            f"'{contract.direction.value}'. Direction is owned by MetricContract."
        )
    _validate_bounds(key, threshold, contract)
    if contract.direction is MetricDirection.NOT_DIRECTIONAL and threshold._has_bound():
        raise EvaluationConfigurationError(
            f"Metric '{key}' is a sample size (not_directional) and cannot carry "
            "an acceptance bound. A change in how many units were evaluated is "
            "not a quality change."
        )


def _validate_bounds(key: str, threshold: MetricThreshold, contract: MetricContract) -> None:
    """Bounds must be inside the metric's contract range.

    A rate cannot silently accept 1.7 and a count cannot silently accept -1.
    """

    aggregation = contract.aggregation
    if aggregation not in {
        MetricAggregation.RATIO_OF_SUMS,
        MetricAggregation.MEAN,
        MetricAggregation.SUM,
    }:
        raise EvaluationConfigurationError(
            f"Metric '{key}' aggregates as '{aggregation}' and has no scalar "
            "acceptance range; a threshold on it would be meaningless."
        )
    for field_name in ("minimum", "maximum", "maximum_regression"):
        value = getattr(threshold, field_name)
        if value is None:
            continue
        if aggregation in {MetricAggregation.RATIO_OF_SUMS, MetricAggregation.MEAN}:
            if not 0.0 <= value <= 1.0:
                raise EvaluationConfigurationError(
                    f"Metric '{key}' is a rate in [0, 1] but {field_name} is "
                    f"{value}. Rates cannot exceed 1 or fall below 0."
                )
        elif value < 0:
            raise EvaluationConfigurationError(
                f"Metric '{key}' is a count and {field_name} is {value}. "
                "Counts cannot be negative."
            )
