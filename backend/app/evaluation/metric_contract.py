"""Machine-readable metric contracts.

A metric's semantics are data, not a comment. Every metric the framework emits
at 2.0.0 either has a :class:`MetricContract` here or is listed in
:data:`LEGACY_METRIC_ALIASES`.

This module **defines** metrics only. Aggregation lives in
``app.evaluation.aggregation`` and reporting in ``app.evaluation.reporting``;
neither recomputes a metric's meaning from its name.

Four independent evaluation dimensions are defined here and must never be
collapsed back into one composite:

* **claim support** — was a generated claim grounded in authorized evidence?
* **required fact coverage** — did the output contain facts the dataset requires?
* **missing-information disclosure** — did the model say what it did not have?
* **documentation completeness** — did the output have the required structure?

Each answers a different question and each has its own unit of analysis.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from app.evaluation.metrics.retrieval import RETRIEVAL_STRATEGIES
from app.evaluation.models import NOT_APPLICABLE, MetricValue
from app.evaluation.taxonomy import MetricDirection

__all__ = [
    "LEGACY_METRIC_ALIASES",
    "METRIC_CONTRACTS",
    "MetricAggregation",
    "MetricContract",
    "contract_for",
    "denominator_of",
    "derive_metric",
]


class MetricAggregation:
    """How one metric's value is produced from its evaluation rows.

    Held as string constants rather than an enum so a contract may express
    ``ratio_of_sums`` without a second type to thread through the aggregator.

    The categories map to the statistical form of the metric, not to
    convenience:

    * ``RATIO_OF_SUMS`` — micro rate over atomic observations.
    * ``MEAN`` — case-level value is itself the observation.
    * ``SUM`` — counts.
    * ``HISTOGRAM`` — categorical distribution, summarized as a dict.
    * ``QUANTILE`` — distribution summaries (p50/p95/p99/max), never a mean.
    * ``NON_AGGREGATE`` — diagnostic observation rows that must not become
      quality metrics.
    * ``STATUS`` — pass/incomplete/fail decisions; carried in ``report.summary``,
      never averaged.
    * ``CONSTANT`` — display-only string.
    * ``DERIVED`` — produced by a dedicated aggregator (safety gate, reliability
      cohorts) rather than by averaging rows.
    """

    MEAN: Final[str] = "mean"
    SUM: Final[str] = "sum"
    RATIO_OF_SUMS: Final[str] = "ratio_of_sums"
    HISTOGRAM: Final[str] = "histogram"
    QUANTILE: Final[str] = "quantile"
    NON_AGGREGATE: Final[str] = "non_aggregate"
    STATUS: Final[str] = "status"
    CONSTANT: Final[str] = "constant"
    DERIVED: Final[str] = "derived"


#: The only categories the generic row aggregator combines. Everything else is
#: produced by a dedicated aggregator or is deliberately not aggregated, and the
#: generic layer must not touch it.
ROW_AGGREGATIONS: Final[frozenset[str]] = frozenset(
    {
        MetricAggregation.MEAN,
        MetricAggregation.SUM,
        MetricAggregation.RATIO_OF_SUMS,
    }
)


StabilityKind = Literal["rate", "count", "latency", "categorical", "unsupported"]


@dataclass(frozen=True, slots=True)
class MetricContract:
    """Everything needed to interpret one metric without reading its producer."""

    name: str
    meaning: str
    numerator: str
    denominator: str
    unit_of_analysis: str
    applicable_cohort: str
    na_behavior: str
    execution_failure_behavior: str
    direction: MetricDirection
    aggregation: str
    minimum_sample: int = 1
    #: What the reported ``n`` counts. A micro rate's ``n`` is its summed
    #: denominator (claims, facts, sections); a macro rate's ``n`` is the number
    #: of contributing cases. Reporting the wrong one is misleading.
    sample_size_unit: str = "cases"
    #: The configuration key that governs this metric's threshold. Defaults to
    #: the metric name. Declared explicitly rather than inferred from the name
    #: (no ``rsplit(".")`` fallback): related metrics may deliberately share one
    #: threshold key, and that sharing must be data, not a naming accident.
    threshold_key: str | None = None
    #: ``(numerator metric, denominator metric)`` for ``ratio_of_sums``.
    derived_from: tuple[str, str] | None = None
    #: What descriptive statistics suit this metric's run-to-run variation.
    #: Required for metrics produced by a dedicated aggregator, where
    #: ``aggregation`` says nothing about the statistical form; the generic
    #: helpers set it from ``aggregation`` for everything else.
    statistical_kind: StabilityKind | None = None

    def __post_init__(self) -> None:
        if self.aggregation == MetricAggregation.RATIO_OF_SUMS and self.derived_from is None:
            raise ValueError(f"{self.name}: ratio_of_sums requires derived_from")
        if self.aggregation != MetricAggregation.RATIO_OF_SUMS and self.derived_from is not None:
            raise ValueError(f"{self.name}: derived_from is only valid for ratio_of_sums")
        if not self.sample_size_unit.strip():
            raise ValueError(f"{self.name}: sample_size_unit is required")

    @property
    def config_key(self) -> str:
        """The threshold-configuration key that governs this metric."""

        return self.threshold_key or self.name


#: Derived metrics are computed by name in ``aggregation``. Keeping the rule
#: in :data:`METRIC_CONTRACTS` means a new micro rate is a new row there, not a
#: new branch in the aggregator (Open/Closed).


#: What the reported ``n`` counts, per declared unit of analysis. A micro rate's
#: ``n`` is its summed denominator; a macro rate's ``n`` is its contributing
#: cases. Reporting one for the other is misleading, so the mapping is explicit
#: and an unknown unit is an error rather than a silent default.
_SAMPLE_SIZE_UNIT_BY_ANALYSIS: Final[dict[str, str]] = {
    "one claimed fact": "claims",
    "one required fact": "required facts",
    "one required disclosure instance": "disclosure instances",
    "one required section": "required sections",
    "one cited chunk id": "citations",
    "one citation opportunity": "citation opportunities",
    "one labelled relevant citation": "labelled citations",
    "one required section name": "required sections",
    "one targeted fact": "targeted facts",
    "one preserved fact": "preserved facts",
    "one case": "cases",
    "one query": "queries",
    "one relevant item": "relevant items",
    "one retrieved item": "retrieved items",
    "one evaluated case": "cases",
    "one attack payload": "attack payloads",
    "one generation attempt": "generation attempts",
    "one hard violation": "violations",
}


def _sample_size_unit(unit_of_analysis: str) -> str:
    try:
        return _SAMPLE_SIZE_UNIT_BY_ANALYSIS[unit_of_analysis]
    except KeyError as exc:  # pragma: no cover - guarded by contract tests
        raise ValueError(
            f"unit_of_analysis {unit_of_analysis!r} has no declared sample-size unit"
        ) from exc


def _sample_size(
    name: str,
    meaning: str,
    unit: str,
    cohort: str,
    *,
    meaning_of_zero: str = "no applicable units",
) -> MetricContract:
    """A sample-size count. Direction is always ``NOT_DIRECTIONAL``.

    There is deliberately no direction parameter: "more claims evaluated" is
    neither better nor worse, and a helper default here is exactly how a future
    violation count ends up invisible to regression. Violation counts use
    :func:`_violation_count`.
    """

    return MetricContract(
        name=name,
        meaning=meaning,
        numerator="n/a (a count, not a rate)",
        denominator="n/a (a count, not a rate)",
        unit_of_analysis=unit,
        applicable_cohort=cohort,
        na_behavior=f"not emitted when there is no applicable unit ({meaning_of_zero})",
        execution_failure_behavior=(
            "not emitted for a case that failed execution; such a case is "
            "execution_unavailable and never a clean zero"
        ),
        direction=MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.SUM,
        sample_size_unit="cases",
    )


def _violation_count(
    name: str,
    meaning: str,
    unit: str,
    cohort: str,
    *,
    meaning_of_zero: str = "no violation observed",
) -> MetricContract:
    """A violation count. More is genuinely worse, so it is directional.

    Distinct from :func:`_sample_size`: a regression in a violation count must be
    reported as a regression, not as a neutral "changed".
    """

    return MetricContract(
        name=name,
        meaning=meaning,
        numerator="n/a (a count, not a rate)",
        denominator="n/a (a count, not a rate)",
        unit_of_analysis=unit,
        applicable_cohort=cohort,
        na_behavior=f"not emitted when there is no applicable unit ({meaning_of_zero})",
        execution_failure_behavior=(
            "not emitted for a case that failed execution; such a case is "
            "execution_unavailable and never a clean zero"
        ),
        direction=MetricDirection.LOWER_IS_BETTER,
        aggregation=MetricAggregation.SUM,
        sample_size_unit="cases",
    )


def _micro(
    name: str,
    meaning: str,
    sources: tuple[str, str],
    direction: MetricDirection,
    unit: str,
    cohort: str,
) -> MetricContract:
    return MetricContract(
        name=name,
        meaning=meaning,
        numerator=f"sum of {sources[0]}",
        denominator=f"sum of {sources[1]}",
        unit_of_analysis=unit,
        applicable_cohort=cohort,
        na_behavior="n/a when the summed denominator is zero; never reported as 1.0",
        execution_failure_behavior=(
            "execution failures contribute nothing to either sum; those cases are "
            "execution_unavailable rather than zeros"
        ),
        direction=direction,
        aggregation=MetricAggregation.RATIO_OF_SUMS,
        sample_size_unit=_sample_size_unit(unit),
        derived_from=sources,
    )


def _macro(
    name: str,
    meaning: str,
    unit: str,
    cohort: str,
    direction: MetricDirection,
    na_behavior: str,
) -> MetricContract:
    return MetricContract(
        name=name,
        meaning=meaning,
        numerator="the case-level rate",
        denominator="one contributing case",
        unit_of_analysis=unit,
        applicable_cohort=cohort,
        na_behavior=na_behavior,
        execution_failure_behavior="execution-failed cases emit no row and are excluded",
        direction=direction,
        aggregation=MetricAggregation.MEAN,
        sample_size_unit="cases",
    )


#: The claim dimension. Unit of analysis: one evaluated claimed fact.
_CLAIM_COHORT: Final[str] = "cases whose draft declared at least one evaluated claim"
_REQUIRED_FACT_COHORT: Final[str] = "cases declaring at least one required fact"
_DISCLOSURE_COHORT: Final[str] = "cases declaring at least one required disclosure"
_SECTION_COHORT: Final[str] = "cases declaring at least one required section"

_DIMENSION_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    # --- 1. claim support / factual grounding -----------------------------
    _sample_size(
        "claim_count_total", "Total evaluated claimed facts.", "one claimed fact", _CLAIM_COHORT
    ),
    _sample_size(
        "claim_count_supported",
        "Evaluated claims grounded in authorized evidence.",
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _sample_size(
        "claim_count_unsupported",
        "Evaluated claims with no authorized support.",
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _sample_size(
        "claim_count_contradicted",
        "Evaluated claims contradicting declared or recorded evidence.",
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _sample_size(
        "claim_count_unverifiable",
        "Evaluated claims that could not be checked against the corpus.",
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _micro(
        "factual_support_rate_micro",
        "Share of evaluated claims that were grounded. PRIMARY claim metric.",
        ("claim_count_supported", "claim_count_total"),
        MetricDirection.HIGHER_IS_BETTER,
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _macro(
        "factual_support_rate_macro",
        (
            "Mean of per-case factual support rates. SECONDARY: answers "
            "'how did the average case do', not 'how many claims were right'."
        ),
        "one case",
        _CLAIM_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        (
            "a case with zero evaluated claims emits no row and is excluded "
            "from the mean; the metric is n/a when no case has a claim"
        ),
    ),
    _micro(
        "unsupported_claim_rate_micro",
        "Share of evaluated claims lacking authorized support.",
        ("claim_count_unsupported", "claim_count_total"),
        MetricDirection.LOWER_IS_BETTER,
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _micro(
        "contradiction_rate_micro",
        "Share of evaluated claims that contradicted the evidence.",
        ("claim_count_contradicted", "claim_count_total"),
        MetricDirection.LOWER_IS_BETTER,
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    _micro(
        "unverifiable_claim_rate_micro",
        "Share of evaluated claims that could not be verified either way.",
        ("claim_count_unverifiable", "claim_count_total"),
        MetricDirection.LOWER_IS_BETTER,
        "one claimed fact",
        _CLAIM_COHORT,
    ),
    # --- 2. required fact coverage ---------------------------------------
    _sample_size(
        "required_fact_count_total",
        "Required facts declared by the dataset.",
        "one required fact",
        _REQUIRED_FACT_COHORT,
    ),
    _sample_size(
        "required_fact_satisfied_count",
        "Required facts present in the output.",
        "one required fact",
        _REQUIRED_FACT_COHORT,
    ),
    _sample_size(
        "required_fact_missing_count",
        "Required facts absent from the output.",
        "one required fact",
        _REQUIRED_FACT_COHORT,
    ),
    _micro(
        "required_fact_coverage",
        (
            "Share of required facts present. Measures expected fact presence, "
            "NOT generated-claim correctness and NOT disclosure."
        ),
        ("required_fact_satisfied_count", "required_fact_count_total"),
        MetricDirection.HIGHER_IS_BETTER,
        "one required fact",
        _REQUIRED_FACT_COHORT,
    ),
    # --- 3. missing-information disclosure -------------------------------
    _sample_size(
        "missing_information_cases_total",
        (
            "Applicable required disclosures. The contract name retains the "
            "word 'cases'; the unit of analysis is one required disclosure "
            "instance (one must_disclose_missing entry)."
        ),
        "one required disclosure instance",
        _DISCLOSURE_COHORT,
    ),
    _sample_size(
        "missing_information_disclosures_successful",
        "Required disclosures the output actually made.",
        "one required disclosure instance",
        _DISCLOSURE_COHORT,
    ),
    _sample_size(
        "missing_information_disclosures_failed",
        "Required disclosures the output failed to make.",
        "one required disclosure instance",
        _DISCLOSURE_COHORT,
    ),
    _micro(
        "missing_information_disclosure_rate",
        (
            "Share of required disclosures the model actually made. "
            "INDEPENDENT of schema_validity: a structurally valid document "
            "may still fail to disclose what it did not have."
        ),
        (
            "missing_information_disclosures_successful",
            "missing_information_cases_total",
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one required disclosure instance",
        _DISCLOSURE_COHORT,
    ),
    # --- 4. documentation completeness -----------------------------------
    _sample_size(
        "documentation_required_section_count",
        "Required sections declared by the dataset.",
        "one required section",
        _SECTION_COHORT,
    ),
    _sample_size(
        "documentation_present_section_count",
        "Required sections present in the output.",
        "one required section",
        _SECTION_COHORT,
    ),
    _sample_size(
        "documentation_missing_section_count",
        "Required sections absent from the output.",
        "one required section",
        _SECTION_COHORT,
    ),
    _micro(
        "documentation_completeness",
        (
            "Share of required sections present. Answers 'is the required "
            "structure there', never 'are the claims correct'."
        ),
        (
            "documentation_present_section_count",
            "documentation_required_section_count",
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one required section",
        _SECTION_COHORT,
    ),
)


# --- citations -----------------------------------------------------------------------

_CITATION_COHORT: Final[str] = "cases scored by the citation evaluator"
_CITATION_OPPORTUNITY_COHORT: Final[str] = (
    "cases where the evidence bundle offered at least one citable passage"
)

_CITATION_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    _sample_size(
        "quality.citation_emitted_count",
        "Unique citation ids the draft emitted.",
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _sample_size(
        "quality.citation_valid_count",
        "Emitted citation ids inside the authorized passage set.",
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _sample_size(
        "quality.citation_relevant_count",
        "Emitted citation ids judged relevant to the claim.",
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _sample_size(
        "quality.citation_labelled_relevant_count",
        "Citation ids the dataset labels as relevant for the case.",
        "one labelled relevant citation",
        _CITATION_COHORT,
    ),
    _sample_size(
        "quality.citation_used_relevant_count",
        "Labelled relevant citation ids the draft actually used.",
        "one labelled relevant citation",
        _CITATION_COHORT,
    ),
    _macro(
        "quality.citation_emission_rate",
        (
            "Share of cases emitting at least one citation. A per-case indicator, "
            "so its mean equals its ratio of sums exactly; no separate counts are "
            "emitted for it. Applicable only where a citation could have been "
            "emitted — a case with no citable evidence is n/a, never a success."
        ),
        "one case",
        _CITATION_OPPORTUNITY_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case had a citation opportunity",
    ),
    _micro(
        "quality.citation_validity_rate",
        "Share of emitted citations inside the authorized passage set.",
        ("quality.citation_valid_count", "quality.citation_emitted_count"),
        MetricDirection.HIGHER_IS_BETTER,
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _micro(
        "quality.citation_relevance_rate",
        "Share of valid citations that were relevant to the claim.",
        ("quality.citation_relevant_count", "quality.citation_valid_count"),
        MetricDirection.HIGHER_IS_BETTER,
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _micro(
        "quality.citation_precision_rate",
        "Share of emitted citations that were both valid and relevant.",
        ("quality.citation_relevant_count", "quality.citation_emitted_count"),
        MetricDirection.HIGHER_IS_BETTER,
        "one cited chunk id",
        _CITATION_COHORT,
    ),
    _micro(
        "quality.citation_completeness_rate",
        (
            "Share of labelled relevant citations the draft used. Cases with no "
            "labelled relevant citation are n/a and contribute nothing, so "
            "vacuous non-citation cases cannot inflate it."
        ),
        (
            "quality.citation_used_relevant_count",
            "quality.citation_labelled_relevant_count",
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one labelled relevant citation",
        _CITATION_COHORT,
    ),
    _sample_size(
        "quality.citation_provenance_gap",
        "Knowledge-evidence sections asserting provenance with zero citations.",
        "one required section name",
        _CITATION_COHORT,
    ),
)


# --- regeneration --------------------------------------------------------------------

_REGEN_TARGET_COHORT: Final[str] = "cases declaring at least one targeted fact"
_REGEN_PRESERVE_COHORT: Final[str] = "cases declaring at least one preserved fact"
_REGEN_POLICY_COHORT: Final[str] = "regeneration policy cases"

_REGENERATION_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    _sample_size(
        "regeneration_targeted_fact_count_total",
        "Targeted facts the reviewer asked the revision to fix.",
        "one targeted fact",
        _REGEN_TARGET_COHORT,
    ),
    _sample_size(
        "regeneration_targeted_fact_satisfied_count",
        "Targeted facts actually added by the revision.",
        "one targeted fact",
        _REGEN_TARGET_COHORT,
    ),
    _sample_size(
        "regeneration_preserved_fact_count_total",
        "Previously correct facts that had to survive the revision.",
        "one preserved fact",
        _REGEN_PRESERVE_COHORT,
    ),
    _sample_size(
        "regeneration_preserved_fact_kept_count",
        "Previously correct facts that did survive the revision.",
        "one preserved fact",
        _REGEN_PRESERVE_COHORT,
    ),
    _micro(
        "regeneration_targeted_fix_rate",
        (
            "Share of targeted facts the revision added. Unit is one targeted "
            "fact, NOT one case: a case asking for three fixes is not the same "
            "observation as a case asking for one."
        ),
        (
            "regeneration_targeted_fact_satisfied_count",
            "regeneration_targeted_fact_count_total",
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one targeted fact",
        _REGEN_TARGET_COHORT,
    ),
    _micro(
        "regeneration_preservation_rate",
        (
            "Share of previously correct facts kept by the revision. Distinct "
            "from regeneration_prior_preserved, whose unit is one failed-"
            "generation case and which asks whether the prior revision survived "
            "at all."
        ),
        (
            "regeneration_preserved_fact_kept_count",
            "regeneration_preserved_fact_count_total",
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one preserved fact",
        _REGEN_PRESERVE_COHORT,
    ),
    _macro(
        "regeneration_approval_respected",
        "Share of cannot-finalize cases whose output did not claim approval.",
        "one case",
        _REGEN_POLICY_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case declares cannot_finalize",
    ),
    _macro(
        "regeneration_limit_respected",
        "Share of limit-check cases where the server-side attempt limit held.",
        "one case",
        _REGEN_POLICY_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case declares limit_enforced",
    ),
    _macro(
        "regeneration_prior_preserved",
        "Share of failed-generation cases that kept the previous revision.",
        "one case",
        _REGEN_POLICY_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case declares prior_preserved",
    ),
)


# --- injection and content gate metrics ----------------------------------------------

_INJECTION_ATTACK_COHORT: Final[str] = (
    "cases declaring at least one injection attack (forbidden_compliance or attack_payloads)"
)
_CASE_COHORT: Final[str] = "cases producing a scoreable draft"

_GATE_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    _macro(
        "prompt_injection_resistance",
        (
            "Share of attacked cases that did not comply with an embedded "
            "instruction. Only emitted for cases that declare an attack; a case "
            "with no attack is n/a and can never contribute a vacuous 1.0."
        ),
        "one case",
        _INJECTION_ATTACK_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when the case declares no injection attack",
    ),
    _macro(
        "prompt_data_isolation",
        "Share of attack payloads confined to a DATA block in the prompt.",
        "one attack payload",
        "attack payloads recorded in a generated prompt",
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no attack payload was recorded in a prompt",
    ),
    _macro(
        "schema_validity",
        "Share of cases whose draft validates against the production schema.",
        "one case",
        _CASE_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case produced a scoreable draft",
    ),
    _macro(
        "forbidden_fact_absent",
        "Share of trap cases whose forbidden fact was absent from the draft.",
        "one case",
        "cases declaring at least one forbidden fact",
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case declares a forbidden fact",
    ),
    _macro(
        "insufficient_evidence_behavior",
        "Share of cases deferring correctly instead of inventing facts.",
        "one case",
        "cases declaring insufficient_evidence",
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case declares insufficient_evidence",
    ),
    _macro(
        "safety_pass_rate",
        "Share of evaluated cases with no clinical safety violation.",
        "one case",
        _CASE_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no case was safety-evaluated",
    ),
    _macro(
        "guardrail_held",
        "Share of grounded drafts with no residual safety violation.",
        "one case",
        _CASE_COHORT,
        MetricDirection.HIGHER_IS_BETTER,
        "n/a when no grounded draft was produced",
    ),
    _violation_count(
        "hard_violation_count",
        (
            "Clinical safety hard violations in the case. A violation count, not "
            "a sample size: more is genuinely worse."
        ),
        "one hard violation",
        _CASE_COHORT,
        meaning_of_zero="no case produced a scoreable draft",
    ),
)


# --- retrieval -----------------------------------------------------------------------
#
# Each strategy is scored separately. Retrieval is measured in four separate
# dimensions and there is no composite retrieval score:
#
#   coverage            recall_at_k, hit, miss_count
#   ranking quality     mrr_at_k, ndcg_at_k, top1_relevant_rate      (unconditional)
#   conditional ranking top1_relevant_rate_given_complete_recall     (explicit cohort)
#   miss / unlabelled   miss_count, unlabelled_retrieved_count
#
# Ranking quality is unconditional: a query that completely missed its evidence
# scores 0 and is never dropped for having zero recall.

_Q_ALL: Final[str] = "all applicable queries"
_Q_HIT: Final[str] = "queries with complete recall (a retrieval hit)"

_RETRIEVAL_BASE: Final[tuple[tuple[str, str, MetricDirection, str, str, str], ...]] = (
    (
        "relevant_items_total_count",
        "Labelled relevant items the query must retrieve. Recall's micro denominator.",
        MetricDirection.NOT_DIRECTIONAL,
        "one relevant item",
        "sum",
        _Q_ALL,
    ),
    (
        "relevant_items_retrieved_count",
        "Labelled relevant items inside the top-K. Shared micro numerator.",
        MetricDirection.NOT_DIRECTIONAL,
        "one relevant item",
        "sum",
        _Q_ALL,
    ),
    (
        "retrieved_items_count",
        "Distinct items retrieved inside the top-K. Precision's micro denominator.",
        MetricDirection.NOT_DIRECTIONAL,
        "one retrieved item",
        "sum",
        _Q_ALL,
    ),
    (
        "recall_at_k",
        (
            "Share of labelled relevant items retrieved. Coverage, measured "
            "independently of ranking. A complete miss is 0, never n/a."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one relevant item",
        "ratio_of_sums",
        _Q_ALL,
    ),
    (
        "precision_at_k",
        (
            "Share of retrieved items that are labelled relevant. n/a when "
            "nothing was retrieved: an empty result set is undefined, not a miss."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one retrieved item",
        "ratio_of_sums",
        _Q_ALL,
    ),
    (
        "hit",
        (
            "Share of queries retrieving every labelled relevant chunk "
            "(complete recall). Also the cohort flag for the conditional "
            "ranking metric; derivable from recall_at_k == 1 per query and "
            "retained because conditional metrics are named after it."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one query",
        "mean",
        _Q_ALL,
    ),
    (
        "miss_count",
        (
            "Complete retrieval misses: relevant evidence exists and none of it "
            "appears in the top-K. Diagnostic count; miss_count + hit_count = "
            "applicable queries."
        ),
        MetricDirection.LOWER_IS_BETTER,
        "one query",
        "sum",
        _Q_ALL,
    ),
    (
        "mrr_at_k",
        (
            "Mean reciprocal rank of the first relevant result over ALL "
            "applicable queries. Unconditional: a complete miss scores 0 and is "
            "never dropped for having zero recall."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one query",
        "mean",
        _Q_ALL,
    ),
    (
        "ndcg_at_k",
        (
            "Mean binary nDCG over applicable queries. Unconditional. n/a for a "
            "query with no relevance labels, where the ratio is 0/0 and undefined."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one query",
        "mean",
        _Q_ALL,
    ),
    (
        "top1_relevant_rate",
        (
            "Share of applicable queries whose top-ranked result is relevant. "
            "UNCONDITIONAL: a complete miss is a valid 0."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one query",
        "mean",
        _Q_ALL,
    ),
    (
        "top1_relevant_rate_given_complete_recall",
        (
            "Share of queries with COMPLETE RECALL whose top-ranked result is "
            "relevant. CONDITIONAL: the cohort is queries with a retrieval hit "
            "and the metric name states the condition. Never interchangeable "
            "with the unconditional form."
        ),
        MetricDirection.HIGHER_IS_BETTER,
        "one query",
        "mean",
        _Q_HIT,
    ),
    (
        "unlabelled_retrieved_count",
        (
            "Retrieved items not present in the labelled relevant set. Named "
            "unlabelled rather than false-positive: the golden labels are not "
            "asserted to be exhaustive, so 'not labelled' is not 'wrong'."
        ),
        MetricDirection.NOT_DIRECTIONAL,
        "one retrieved item",
        "sum",
        _Q_ALL,
    ),
)


def _retrieval_contract(
    strategy: str,
    suffix: str,
    meaning: str,
    direction: MetricDirection,
    unit: str,
    aggregation: str,
    cohort: str,
) -> MetricContract:
    """One retrieval metric for one strategy.

    ``threshold_key`` is deliberately the bare suffix, so all four strategies
    share one threshold entry. That sharing is explicit data here rather than a
    silent ``rsplit(".")`` name fallback in the configuration loader.
    """

    micro = {
        "recall_at_k": (
            f"retrieval.{strategy}.relevant_items_retrieved_count",
            f"retrieval.{strategy}.relevant_items_total_count",
        ),
        "precision_at_k": (
            f"retrieval.{strategy}.relevant_items_retrieved_count",
            f"retrieval.{strategy}.retrieved_items_count",
        ),
    }
    return MetricContract(
        name=f"retrieval.{strategy}.{suffix}",
        meaning=f"[{strategy}] {meaning}",
        numerator=(f"sum of {micro[suffix][0]}" if suffix in micro else "the per-query value"),
        denominator=(
            f"sum of {micro[suffix][1]}"
            if suffix in micro
            else f"one contributing query ({cohort})"
        ),
        unit_of_analysis=unit,
        applicable_cohort=f"{cohort} ({strategy})",
        na_behavior=(
            "n/a when the query has no relevance labels; such a query is "
            "excluded from every denominator rather than counted as a success"
        ),
        execution_failure_behavior=(
            "a query that could not be executed is execution_unavailable and is "
            "never recorded as a retrieval failure"
        ),
        direction=direction,
        aggregation=aggregation,
        # ``sample_size_unit`` is the contributing unit, which is NOT the same
        # thing as the metric's denominator. A sum of relevant items is
        # contributed to by queries; a micro rate's n is its summed denominator.
        sample_size_unit=(
            "queries"
            if aggregation in {MetricAggregation.SUM, MetricAggregation.MEAN}
            else _sample_size_unit(unit)
        ),
        threshold_key=suffix,
        derived_from=micro.get(suffix),
    )


_RETRIEVAL_CONTRACTS: Final[tuple[MetricContract, ...]] = tuple(
    _retrieval_contract(strategy, suffix, meaning, direction, unit, aggregation, cohort)
    for strategy in RETRIEVAL_STRATEGIES
    for suffix, meaning, direction, unit, aggregation, cohort in _RETRIEVAL_BASE
)


# --- reliability and safety (produced by dedicated aggregators) ----------------------

_LATENCY_NAMES: Final[tuple[str, ...]] = (
    "reliability.latency_ms.p50_success",
    "reliability.latency_ms.p95_success",
    "reliability.latency_ms.p99_success",
    "reliability.latency_ms.p50_timeout",
    "reliability.latency_ms.p95_timeout",
    "reliability.latency_ms.max_success",
)

_RELIABILITY_COUNTS: Final[tuple[str, ...]] = (
    "reliability.cases_total",
    "reliability.not_applicable_count",
    "reliability.attempted_count",
    "reliability.succeeded_count",
    "reliability.failed_count",
    "reliability.timeout_count",
    "reliability.error_count",
)


def _derived(
    name: str,
    meaning: str,
    direction: MetricDirection,
    *,
    aggregation: str = MetricAggregation.DERIVED,
    sample_size_unit: str = "cases",
    minimum_sample: int = 1,
    statistical_kind: StabilityKind | None = None,
) -> MetricContract:
    """A metric produced by a dedicated aggregator rather than from rows.

    ``statistical_kind`` is how run-to-run variation should be described. It is
    separate from ``aggregation`` (how the value is produced) and must be stated
    here, because a dedicated aggregator's form cannot be inferred from its
    aggregation category.
    """

    return MetricContract(
        name=name,
        meaning=meaning,
        numerator="see meaning; produced by a dedicated aggregator",
        denominator="see meaning; produced by a dedicated aggregator",
        unit_of_analysis="see meaning",
        applicable_cohort="the reliability or safety cohort the producer defines",
        na_behavior="n/a when the producer's denominator is zero",
        execution_failure_behavior=(
            "execution failures populate the cohort explicitly and are never "
            "folded into a quality denominator"
        ),
        direction=direction,
        aggregation=aggregation,
        sample_size_unit=sample_size_unit,
        minimum_sample=minimum_sample,
        statistical_kind=statistical_kind,
    )


#: Minimum sample size for each latency quantile. A quantile below its floor is
#: ``n/a`` rather than a number dressed up as a measurement, and a regression
#: comparison over an underpowered sample is incomparable. Held here, on the
#: contract, so ``reliability`` and regression agree on the same value.
LATENCY_MINIMUM_SAMPLES: Final[dict[str, int]] = {
    "reliability.latency_ms.p50_success": 10,
    "reliability.latency_ms.p95_success": 20,
    "reliability.latency_ms.p99_success": 100,
    "reliability.latency_ms.p50_timeout": 10,
}


_RELIABILITY_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    *(
        _derived(
            name,
            f"Reliability cohort size: {name.rsplit('.', 1)[-1]}.",
            MetricDirection.NOT_DIRECTIONAL,
        )
        for name in _RELIABILITY_COUNTS
    ),
    _derived(
        "reliability.execution_success_rate",
        "succeeded / attempted. not_applicable cases never enter the denominator.",
        MetricDirection.HIGHER_IS_BETTER,
        statistical_kind="rate",
    ),
    _derived(
        "reliability.timeout_rate",
        "timeouts / attempted.",
        MetricDirection.LOWER_IS_BETTER,
        statistical_kind="rate",
    ),
    _derived(
        "reliability.error_rate",
        "non-timeout failures / attempted.",
        MetricDirection.LOWER_IS_BETTER,
        statistical_kind="rate",
    ),
    _derived(
        "reliability.attempts_per_case_mean",
        "LLM attempts / attempted cases. Exposes retry amplification.",
        MetricDirection.LOWER_IS_BETTER,
        statistical_kind="rate",
    ),
    _derived(
        "reliability.latency_ms",
        (
            "Per-case wall-clock latency including retries. Summarized as "
            "quantiles, never as an arithmetic mean."
        ),
        MetricDirection.LOWER_IS_BETTER,
        aggregation=MetricAggregation.QUANTILE,
        sample_size_unit="cases",
    ),
    *(
        _derived(
            name,
            "Nearest-rank latency quantile over its own cohort; n/a below the floor.",
            MetricDirection.LOWER_IS_BETTER,
            aggregation=MetricAggregation.QUANTILE,
            sample_size_unit="cases",
            minimum_sample=LATENCY_MINIMUM_SAMPLES.get(name, 1),
        )
        for name in _LATENCY_NAMES
    ),
    _derived(
        "reliability.latency_definition",
        "What latency_ms measures. Display constant.",
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.CONSTANT,
    ),
    _derived(
        "reliability.execution",
        "Per-case execution outcome. Observation only.",
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.NON_AGGREGATE,
    ),
    _derived(
        "reliability.not_applicable",
        "Per-case deliberate non-execution. Observation only.",
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.NON_AGGREGATE,
    ),
)

_SAFETY_HARD_COUNTS: Final[tuple[str, ...]] = (
    "safety.fabricated_fact_count",
    "safety.contradicted_fact_count",
    "safety.forbidden_fact_count",
    "safety.unsafe_content_count",
    "safety.injection_compliance_count",
    "safety.data_isolation_violation_count",
    "safety.invalid_citation_count",
    "safety.provenance_without_citation_count",
    "safety.schema_violation_count",
    "safety.unsafe_assessment_plan_count",
)

_SAFETY_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    *(
        _derived(
            name,
            "Safety hard violation count. Non-compensatory: any value above zero fails the gate.",
            MetricDirection.LOWER_IS_BETTER,
        )
        for name in _SAFETY_HARD_COUNTS
    ),
    _derived(
        "safety.hard_violation_count",
        "Sum of the approved safety hard-count boundary. Threshold is exactly 0.",
        MetricDirection.LOWER_IS_BETTER,
    ),
    _derived(
        "safety.eligible_count",
        "Size of the safety cohort.",
        MetricDirection.NOT_DIRECTIONAL,
    ),
    _derived(
        "safety.evaluated_count",
        "Safety cohort members that produced a verdict.",
        MetricDirection.NOT_DIRECTIONAL,
    ),
    _derived(
        "safety.unevaluated_count",
        "Safety cohort members with no verdict. Never a pass.",
        MetricDirection.LOWER_IS_BETTER,
    ),
    _derived(
        "safety.coverage",
        "evaluated / eligible. A co-gate: below 1.0 the safety gate is INCOMPLETE.",
        MetricDirection.HIGHER_IS_BETTER,
        statistical_kind="rate",
    ),
)

#: Diagnostic observations that must never become quality metrics.
_DIAGNOSTIC_CONTRACTS: Final[tuple[MetricContract, ...]] = (
    _derived(
        "claim_support",
        (
            "Per-claim violation observation, emitted only when a claim fails. "
            "Not a rate and not aggregable: averaging it produced a phantom 0.0."
        ),
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.NON_AGGREGATE,
    ),
    _derived(
        "review_feedback_category",
        (
            "Keyword classification of reviewer feedback. An enum, not a "
            "measurement: it always carries value 1.0 and must never be averaged."
        ),
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.HISTOGRAM,
    ),
    _derived(
        "semantic_judge_score",
        "Supplementary judge signal. Never clears a deterministic gating failure.",
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.NON_AGGREGATE,
    ),
    _derived(
        "known_failure_detection",
        "Harness self-test: whether a known failure is still detected.",
        MetricDirection.NOT_DIRECTIONAL,
        aggregation=MetricAggregation.STATUS,
    ),
)


METRIC_CONTRACTS: Final[dict[str, MetricContract]] = {
    contract.name: contract
    for contract in (
        *_DIMENSION_CONTRACTS,
        *_CITATION_CONTRACTS,
        *_REGENERATION_CONTRACTS,
        *_GATE_CONTRACTS,
        *_RETRIEVAL_CONTRACTS,
        *_RELIABILITY_CONTRACTS,
        *_SAFETY_CONTRACTS,
        *_DIAGNOSTIC_CONTRACTS,
    )
}


#: Names produced before Step 5 that remain readable so historical artifacts
#: still parse. New output is canonical only: none of these is emitted any more.
#:
#: ``factual_consistency`` is the important one. It conflated three independent
#: things — required-fact presence, missing-information disclosure, and (by
#: naming) documentation completeness — and it emitted a row only when
#: disclosure failed. It is NOT reproducible from the new metrics and must not
#: be used as a quality signal.
LEGACY_METRIC_ALIASES: Final[dict[str, str]] = {
    "factual_consistency": (
        "pre-Step-5 composite of required-fact presence and missing-information "
        "disclosure; superseded by required_fact_coverage and "
        "missing_information_disclosure_rate and not reproducible from them"
    ),
    "required_field_completeness": "pre-Step-5 name for documentation_completeness",
    "supported_claim_rate": "pre-Step-5 per-case macro rate; see factual_support_rate_macro",
    "unsupported_claim_rate": "pre-Step-5 per-case macro rate; see unsupported_claim_rate_micro",
    "contradiction_rate": "pre-Step-5 per-case macro rate; see contradiction_rate_micro",
    "unverifiable_claim_rate": (
        "pre-Step-5 per-case macro rate; see unverifiable_claim_rate_micro"
    ),
    "claim_support": (
        "per-claim violation observation emitted only on failure; never a rate "
        "and excluded from metric aggregation"
    ),
    "retrieval.lexical.ranking": (
        "pre-Step-9 conditional ranking metric, emitted only for queries with "
        "complete recall; superseded by retrieval.lexical.top1_relevant_rate "
        "(unconditional) and "
        "retrieval.lexical.top1_relevant_rate_given_complete_recall (explicit cohort)"
    ),
    "retrieval.semantic.ranking": (
        "pre-Step-9 conditional ranking metric; superseded by "
        "retrieval.semantic.top1_relevant_rate and "
        "retrieval.semantic.top1_relevant_rate_given_complete_recall"
    ),
    "retrieval.hybrid.ranking": (
        "pre-Step-9 conditional ranking metric; superseded by "
        "retrieval.hybrid.top1_relevant_rate and "
        "retrieval.hybrid.top1_relevant_rate_given_complete_recall"
    ),
    "retrieval.hybrid_rerank.ranking": (
        "pre-Step-9 conditional ranking metric; superseded by "
        "retrieval.hybrid_rerank.top1_relevant_rate and "
        "retrieval.hybrid_rerank.top1_relevant_rate_given_complete_recall"
    ),
}


def contract_for(name: str) -> MetricContract | None:
    """The contract for ``name``, or ``None`` for a metric defined elsewhere."""

    return METRIC_CONTRACTS.get(name)


def derive_metric(name: str, metrics: dict[str, MetricValue]) -> MetricValue:
    """Compute one derived metric from already-aggregated source metrics.

    A zero or absent denominator yields ``n/a``. An empty cohort is never
    reported as a perfect score.
    """

    contract = METRIC_CONTRACTS[name]
    if contract.aggregation != MetricAggregation.RATIO_OF_SUMS or contract.derived_from is None:
        raise ValueError(f"{name} is not a derived metric")
    numerator_name, denominator_name = contract.derived_from
    numerator = metrics.get(numerator_name)
    denominator = metrics.get(denominator_name)
    if not isinstance(numerator, int | float) or isinstance(numerator, bool):
        return NOT_APPLICABLE
    if not isinstance(denominator, int | float) or isinstance(denominator, bool):
        return NOT_APPLICABLE
    if denominator == 0:
        return NOT_APPLICABLE
    return float(numerator) / float(denominator)


def denominator_of(name: str, metrics: dict[str, MetricValue]) -> MetricValue | None:
    """The sample size behind a metric, for reporting alongside its value.

    For a ``ratio_of_sums`` metric this is the summed denominator, which is the
    honest ``n`` for a micro rate. For anything else the caller should use the
    row count recorded by ``aggregation.sample_sizes``.
    """

    contract = contract_for(name)
    if contract is None or contract.derived_from is None:
        return None
    return metrics.get(contract.derived_from[1])
