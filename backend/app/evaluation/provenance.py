"""Provenance, fingerprinting and comparability for regression analysis.

A metric value alone cannot establish that two evaluation runs are comparable.
This module records **why** a run measured what it measured, hashes the part of
that provenance which determines comparability, and decides — once, centrally —
whether two runs may be compared at all.

Three kinds of provenance are kept apart deliberately (:class:`DimensionClass`):

``MEASUREMENT_DEFINITION``
    What the number *means*. If this differs the runs measure different things
    and no directional claim is possible.

``EXPERIMENTAL``
    What was deliberately varied — model, prompt, corpus, embedding, reranker.
    Differing here is the point of a regression run and is reported as the
    declared change.

``ACCEPTANCE``
    Which bounds gate a run. A changed acceptance threshold does **not** change
    what was measured, so it never invalidates a measurement comparison; it is
    reported separately as ``acceptance_changed``.

When the architecture cannot tell which of the two a difference is, the
comparison fails closed with a reason code rather than guessing.
"""

from __future__ import annotations

import hashlib
import json
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "ComparabilityDecision",
    "ComparabilityReason",
    "DimensionClass",
    "ProvenanceDimension",
    "RunProvenance",
    "acceptance_fingerprint",
    "assess_comparability",
    "comparability_fingerprint",
    "dataset_fingerprint",
    "metric_contract_fingerprint",
]


class ComparabilityReason(str, Enum):
    """Typed explanation for why a metric or pair of runs is not comparable."""

    DATASET_MISMATCH = "dataset_mismatch"
    EVALUATOR_VERSION_MISMATCH = "evaluator_version_mismatch"
    MEASUREMENT_PROVENANCE_MISMATCH = "measurement_provenance_mismatch"
    METRIC_CONTRACT_MISMATCH = "metric_contract_mismatch"
    AGGREGATION_MISMATCH = "aggregation_mismatch"
    DIRECTION_MISMATCH = "direction_mismatch"
    SAMPLE_SIZE_UNIT_MISMATCH = "sample_size_unit_mismatch"
    INSUFFICIENT_SAMPLE = "insufficient_sample"
    MISSING_PROVENANCE = "missing_provenance"
    N_A_BASELINE = "n_a_baseline"
    N_A_CANDIDATE = "n_a_candidate"
    N_A_BOTH = "n_a_both"
    UNAVAILABLE_BASELINE = "unavailable_baseline"
    UNAVAILABLE_CANDIDATE = "unavailable_candidate"
    UNKNOWN_METRIC = "unknown_metric"


class DimensionClass(str, Enum):
    """How a provenance difference affects comparability."""

    MEASUREMENT_DEFINITION = "measurement_definition"
    EXPERIMENTAL = "experimental"


class ProvenanceDimension(str, Enum):
    EVALUATOR_VERSION = "evaluator_version"
    DATASET_NAME = "dataset_name"
    DATASET_VERSION = "dataset_version"
    DATASET_FINGERPRINT = "dataset_fingerprint"
    LIVE_LLM = "live_llm"
    RANKING_SOURCE = "ranking_source"
    MEASUREMENT_CONFIGURATION = "measurement_configuration"
    ASSERTION_LEXICON_VERSION = "assertion_lexicon_version"
    LLM_PROVIDER = "llm_provider"
    LLM_MODEL = "llm_model"
    PROMPT_VERSIONS = "prompt_versions"
    EMBEDDING_MODEL = "embedding_model"
    RERANKER_MODEL = "reranker_model"
    CORPUS_VERSION = "corpus_version"


#: Which differences invalidate a comparison and which are the experiment.
#:
#: ``live_llm`` and ``ranking_source`` are measurement definitions, not knobs:
#: a fixture run scores stored candidates while a live run generates them, and
#: ``captured_fixture`` versus ``live_index`` changes where a ranking came from.
#: Comparing across either would compare two different measurements.
DIMENSION_CLASSES: dict[ProvenanceDimension, DimensionClass] = {
    ProvenanceDimension.EVALUATOR_VERSION: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.DATASET_NAME: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.DATASET_VERSION: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.DATASET_FINGERPRINT: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.LIVE_LLM: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.RANKING_SOURCE: DimensionClass.MEASUREMENT_DEFINITION,
    ProvenanceDimension.MEASUREMENT_CONFIGURATION: DimensionClass.MEASUREMENT_DEFINITION,
    # The cue lexicon defines what a grounding verdict means. Two runs built on
    # different lexicons measure different things, so a lexicon edit must be
    # visible to comparability rather than silently assumed equivalent.
    ProvenanceDimension.ASSERTION_LEXICON_VERSION: DimensionClass.MEASUREMENT_DEFINITION,
    # The independent variables a regression run exists to measure.
    ProvenanceDimension.LLM_PROVIDER: DimensionClass.EXPERIMENTAL,
    ProvenanceDimension.LLM_MODEL: DimensionClass.EXPERIMENTAL,
    ProvenanceDimension.PROMPT_VERSIONS: DimensionClass.EXPERIMENTAL,
    ProvenanceDimension.EMBEDDING_MODEL: DimensionClass.EXPERIMENTAL,
    ProvenanceDimension.RERANKER_MODEL: DimensionClass.EXPERIMENTAL,
    ProvenanceDimension.CORPUS_VERSION: DimensionClass.EXPERIMENTAL,
}

#: Thresholds gate a run but do not define what a metric measures. Changing one
#: must never invalidate a measurement comparison, and must be reported.
ACCEPTANCE_FIELDS: tuple[str, ...] = ("metrics",)


class RunProvenance(BaseModel):
    """Everything a run legitimately knows about how it produced its numbers.

    Fields are optional so a pre-Step-8 artifact still loads; a missing required
    dimension makes the comparison ``missing_provenance`` rather than silently
    assumed equal.
    """

    model_config = ConfigDict(extra="forbid")

    evaluator_version: str | None = None
    dataset_name: str | None = None
    dataset_version: str | None = None
    dataset_fingerprint: str | None = None
    live_llm: bool | None = None
    ranking_source: str | None = None
    measurement_configuration: dict[str, object] = Field(default_factory=dict)
    #: Version of the deterministic assertion lexicon the run classified with.
    #: Optional so a pre-fix artifact still loads; its absence makes a
    #: comparison fail closed rather than assuming two lexicons agree.
    assertion_lexicon_version: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    prompt_versions: list[str] = Field(default_factory=list)
    embedding_model: str | None = None
    reranker_model: str | None = None
    corpus_version: str | None = None

    def value_of(self, dimension: ProvenanceDimension) -> object:
        return getattr(self, dimension.value)


def dataset_fingerprint(dataset: object) -> str:
    """Content hash of an evaluation dataset.

    Two datasets with the same name and version are not thereby the same
    dataset; this hash makes a content edit visible to comparability.
    """

    cases = [case.model_dump(mode="json") for case in getattr(dataset, "cases", [])]
    return _sha256(
        {
            "name": getattr(dataset, "name", None),
            "version": getattr(dataset, "version", None),
            "cases": cases,
        }
    )


def _canonical(payload: object) -> str:
    """Deterministic serialization: sorted keys, no incidental whitespace.

    Dictionary insertion order must never influence a fingerprint.
    """

    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256(payload: object) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def comparability_fingerprint(provenance: RunProvenance) -> str:
    """Hash of the provenance that determines comparability.

    Only ``MEASUREMENT_DEFINITION`` dimensions contribute, so an experimental
    change (new model, new prompt) leaves this stable while a change to what the
    metric *means* changes it. Transient metadata — ``run_id``, ``created_at``,
    output paths, machine identity — is excluded by construction because it is
    not part of :class:`RunProvenance`.
    """

    payload = {
        dimension.value: provenance.value_of(dimension)
        for dimension in ProvenanceDimension
        if DIMENSION_CLASSES[dimension] is DimensionClass.MEASUREMENT_DEFINITION
    }
    return _sha256(payload)


def acceptance_fingerprint(metric_configuration: dict[str, object]) -> str:
    """Hash of the acceptance thresholds only.

    Kept apart from :func:`comparability_fingerprint` so a threshold edit is
    reported as ``acceptance_changed`` without invalidating the measurement.
    """

    return _sha256({field: metric_configuration.get(field) for field in ACCEPTANCE_FIELDS})


def metric_contract_fingerprint(contract: object) -> str:
    """Hash of a contract's measurement-defining fields.

    Identity, aggregation, direction and sample-size unit together determine
    what a metric means. If any of them move, the metric is a different
    measurement and old and new values must not be compared.
    """

    return _sha256(
        {
            "name": getattr(contract, "name", None),
            "aggregation": getattr(contract, "aggregation", None),
            "direction": getattr(getattr(contract, "direction", None), "value", None),
            "sample_size_unit": getattr(contract, "sample_size_unit", None),
            "unit_of_analysis": getattr(contract, "unit_of_analysis", None),
            "derived_from": list(getattr(contract, "derived_from", None) or ()),
        }
    )


class ComparabilityDecision(BaseModel):
    """Whether two runs may be compared, and exactly why not when they may not."""

    model_config = ConfigDict(extra="forbid")

    comparable: bool
    reasons: list[ComparabilityReason] = Field(default_factory=list)
    #: Dimensions that differ but are the declared experiment.
    experimental_differences: list[str] = Field(default_factory=list)
    #: True when acceptance thresholds differ. Never affects ``comparable``.
    acceptance_changed: bool = False

    @property
    def reason(self) -> str | None:
        return self.reasons[0].value if self.reasons else None


def assess_comparability(
    baseline: RunProvenance, candidate: RunProvenance
) -> ComparabilityDecision:
    """Decide comparability from provenance alone. Pure and deterministic."""

    reasons: list[ComparabilityReason] = []
    experimental: list[str] = []

    if (
        baseline.dataset_name is None
        or candidate.dataset_name is None
        or baseline.dataset_version is None
        or candidate.dataset_version is None
    ):
        reasons.append(ComparabilityReason.MISSING_PROVENANCE)
    else:
        if (baseline.dataset_name, baseline.dataset_version) != (
            candidate.dataset_name,
            candidate.dataset_version,
        ):
            reasons.append(ComparabilityReason.DATASET_MISMATCH)

    if baseline.evaluator_version is None or candidate.evaluator_version is None:
        reasons.append(ComparabilityReason.MISSING_PROVENANCE)
    elif baseline.evaluator_version != candidate.evaluator_version:
        reasons.append(ComparabilityReason.EVALUATOR_VERSION_MISMATCH)

    for dimension, classification in DIMENSION_CLASSES.items():
        if dimension in {
            ProvenanceDimension.DATASET_NAME,
            ProvenanceDimension.DATASET_VERSION,
            ProvenanceDimension.EVALUATOR_VERSION,
        }:
            continue
        left = baseline.value_of(dimension)
        right = candidate.value_of(dimension)
        if left is None or right is None:
            # A required dimension that neither run recorded cannot be assumed
            # equal. Dataset content is the one that must exist.
            if dimension is ProvenanceDimension.DATASET_FINGERPRINT:
                reasons.append(ComparabilityReason.MISSING_PROVENANCE)
            continue
        if left == right:
            continue
        if classification is DimensionClass.MEASUREMENT_DEFINITION:
            reasons.append(ComparabilityReason.MEASUREMENT_PROVENANCE_MISMATCH)
        else:
            experimental.append(dimension.value)

    return ComparabilityDecision(
        comparable=not reasons,
        reasons=sorted(set(reasons), key=lambda item: item.value),
        experimental_differences=sorted(experimental),
    )
