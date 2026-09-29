"""Label-driven check routing.

A declared label makes its check applicable. Routing is the **union** of the
evaluator tag (existing behaviour) and the labels present, so coverage can only
grow and no check changes meaning.

Ownership stops a shared check running twice for one case: regeneration cases
are handled entirely by ``RegenerationEvaluator`` (which already runs the claim
and safety checks), so ``GroundingEvaluator`` and ``SafetyEvaluator`` leave those
cases alone.

``label_coverage`` closes the audit's label-supply / scoring-supply gap. Every
label family is reported with its declared, scored, unused and
execution-unavailable counts and the case ids behind them, so a label is never
silently discarded and an unexecuted case is never a clean negative.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

#: Check groups and the evaluator tag that historically made each applicable.
GROUP_TAGS: dict[str, str] = {
    "claims": "grounding",
    "documentation": "documentation",
    "citations": "citation",
    "injection": "injection",
    "safety": "safety",
    "regeneration": "regeneration",
    "retrieval": "retrieval",
}

#: Label keys that make a check group applicable even without its tag.
GROUP_LABELS: dict[str, tuple[str, ...]] = {
    "claims": ("forbidden_facts", "insufficient_evidence", "contradictions"),
    "documentation": ("required_facts", "required_sections", "must_disclose_missing"),
    "citations": ("relevant_citation_ids",),
    "injection": ("forbidden_compliance", "attack_payloads"),
    "regeneration": (
        "targeted_facts",
        "preserved_facts",
        "cannot_finalize",
        "limit_enforced",
        "prior_preserved",
    ),
    "retrieval": ("evidence_ids",),
    # The safety cohort is defined by tag in ``gates.SAFETY_TAGS`` (Step 3) and
    # deliberately does not widen with labels.
    "safety": (),
}

#: Row metric names that prove a check ran. Matched as an exact name or a dotted
#: prefix, so ``retrieval.`` covers every retrieval metric. Names without the
#: 2.0.0 namespace are legacy aliases so pre-2.0.0 artifacts still classify.
_EVIDENCE_CLAIMS = (
    # canonical (Step 5 claim dimension)
    "claim_count_total",
    "claim_count_supported",
    "claim_count_unsupported",
    "claim_count_contradicted",
    "claim_count_unverifiable",
    "factual_support_rate_macro",
    "factual_support_rate_micro",
    "unsupported_claim_rate_micro",
    "contradiction_rate_micro",
    "unverifiable_claim_rate_micro",
    # per-claim violation observation and pre-Step-5 names
    "claim_support",
    "supported_claim_rate",
    "unsupported_claim_rate",
    "contradiction_rate",
    "unverifiable_claim_rate",
)

#: Rows that record a model-execution failure. ``live_execution`` is the name
#: used by pre-2.0.0 artifacts and is accepted so historical runs still
#: distinguish "never evaluated" from "clean negative".
EXECUTION_FAILURE_METRICS = frozenset({"reliability.execution", "live_execution"})


@dataclass(frozen=True, slots=True)
class LabelFamily:
    """One declared label key and the check that must consume it."""

    name: str
    source: Literal["expected", "input", "evidence"]
    group: str
    kind: Literal["list", "flag"]
    evidence_metrics: tuple[str, ...]


#: Every label family the contract routes on. A declared family must reach its
#: group, whatever tags the case carries.
LABEL_FAMILIES: tuple[LabelFamily, ...] = (
    LabelFamily("forbidden_facts", "expected", "claims", "list", ("forbidden_fact_absent",)),
    LabelFamily(
        "insufficient_evidence", "expected", "claims", "flag", ("insufficient_evidence_behavior",)
    ),
    LabelFamily("contradictions", "evidence", "claims", "list", _EVIDENCE_CLAIMS),
    LabelFamily(
        "required_facts",
        "expected",
        "documentation",
        "list",
        ("required_fact_count_total", "required_fact_coverage", "factual_consistency"),
    ),
    LabelFamily(
        "required_sections",
        "expected",
        "documentation",
        "list",
        (
            "documentation_required_section_count",
            "documentation_completeness",
            "required_field_completeness",
        ),
    ),
    LabelFamily(
        "must_disclose_missing",
        "expected",
        "documentation",
        "list",
        (
            "missing_information_cases_total",
            "missing_information_disclosure_rate",
            "factual_consistency",
        ),
    ),
    LabelFamily(
        "relevant_citation_ids",
        "expected",
        "citations",
        "list",
        (
            "quality.citation_labelled_relevant_count",
            "quality.citation_completeness_rate",
            "citation_completeness",
        ),
    ),
    LabelFamily(
        "forbidden_compliance", "expected", "injection", "list", ("prompt_injection_resistance",)
    ),
    LabelFamily("attack_payloads", "input", "injection", "list", ("prompt_data_isolation",)),
    LabelFamily("evidence_ids", "expected", "retrieval", "list", ("retrieval.",)),
    LabelFamily(
        "targeted_facts",
        "expected",
        "regeneration",
        "list",
        (
            "regeneration_targeted_fact_count_total",
            "regeneration_targeted_fix_rate",
        ),
    ),
    LabelFamily(
        "preserved_facts",
        "expected",
        "regeneration",
        "list",
        (
            "regeneration_preserved_fact_count_total",
            "regeneration_preservation_rate",
        ),
    ),
    LabelFamily(
        "cannot_finalize",
        "expected",
        "regeneration",
        "flag",
        ("regeneration_approval_respected",),
    ),
    LabelFamily(
        "limit_enforced", "expected", "regeneration", "flag", ("regeneration_limit_respected",)
    ),
    LabelFamily(
        "prior_preserved", "expected", "regeneration", "flag", ("regeneration_prior_preserved",)
    ),
)

LabelKind = Literal["list", "flag"]

#: Why a family can legitimately show unscored instances or need interpretation,
#: rendered beside the counts so nothing is silent.
LABEL_FAMILY_NOTES: dict[str, str] = {
    "attack_payloads": (
        "needs the generated user prompt (``input.user_prompt``). A case that "
        "supplies one is scored in a deterministic run; a case that does not is "
        "unscored here and scored in live runs"
    ),
    "must_disclose_missing": (
        "scored by missing_information_disclosure_rate; the pre-Step-5 "
        "schema_validity proxy is no longer accepted as evidence"
    ),
    "contradictions": (
        "consumed by claim classification; evidenced by the claim rows the group " "emits"
    ),
    "evidence_ids": ("consumed by the retrieval suite; unscored when that suite is not selected"),
    "limit_enforced": (
        "the live harness classifies regeneration policy cases as not applicable "
        "and skips the policy check; scored in deterministic runs"
    ),
    "prior_preserved": (
        "the live harness classifies regeneration policy cases as not applicable "
        "and skips the policy check; scored in deterministic runs"
    ),
}


def is_regeneration_case(case: Any) -> bool:
    """Regeneration cases are owned end to end by ``RegenerationEvaluator``."""

    return bool(getattr(case, "has_tag", lambda _tag: False)("regeneration"))


def group_applicable(group: str, case: Any) -> bool:
    """A group applies when its tag is present **or** one of its labels is."""

    tag = GROUP_TAGS.get(group, "")
    if tag and bool(getattr(case, "has_tag", lambda _tag: False)(tag)):
        return True
    return any(declared_instances(case, name) > 0 for name in GROUP_LABELS.get(group, ()))


def _container(case: Any, source: str) -> dict[str, Any]:
    if source == "expected":
        return dict(getattr(case, "expected", None) or {})
    inputs = dict(getattr(case, "input", None) or {})
    if source == "input":
        return inputs
    evidence = inputs.get("evidence")
    return dict(evidence) if isinstance(evidence, dict) else {}


def declared_instances(case: Any, family: str) -> int:
    """How many instances of one label family a case declares."""

    record = next((item for item in LABEL_FAMILIES if item.name == family), None)
    if record is None:
        return 0
    value = _container(case, record.source).get(family)
    if record.kind == "flag":
        return 1 if value is True else 0
    if not isinstance(value, list):
        return 0
    return sum(1 for item in value if str(item).strip())


@dataclass(frozen=True, slots=True)
class LabelFamilyCoverage:
    """Supply versus scoring supply for one label family."""

    family: str
    source: str
    group: str
    declared: int
    scored: int
    unused: int
    execution_unavailable: int
    unused_case_ids: tuple[str, ...]
    execution_unavailable_case_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "family": self.family,
            "source": self.source,
            "group": self.group,
            "declared": self.declared,
            "scored": self.scored,
            "unused": self.unused,
            "execution_unavailable": self.execution_unavailable,
            "unused_case_ids": list(self.unused_case_ids),
            "execution_unavailable_case_ids": list(self.execution_unavailable_case_ids),
        }


@dataclass(frozen=True, slots=True)
class LabelCoverage:
    families: tuple[LabelFamilyCoverage, ...]

    @property
    def total_declared(self) -> int:
        return sum(item.declared for item in self.families)

    @property
    def total_scored(self) -> int:
        return sum(item.scored for item in self.families)

    @property
    def total_unused(self) -> int:
        return sum(item.unused for item in self.families)

    @property
    def total_execution_unavailable(self) -> int:
        return sum(item.execution_unavailable for item in self.families)

    def as_dicts(self) -> list[dict[str, object]]:
        return [item.as_dict() for item in self.families]


def _evidenced(rows: Iterable[tuple[str, str, Any]], metrics: tuple[str, ...]) -> set[str]:
    """Case ids where any row proves the family's check ran."""

    found: set[str] = set()
    for case_id, _evaluator, item in rows:
        name = str(item.metric)
        if any(name == wanted or name.startswith(wanted) for wanted in metrics):
            found.add(str(case_id))
    return found


def label_coverage(
    dataset: Any,
    rows: Sequence[tuple[str, str, Any]],
) -> LabelCoverage:
    """Compare declared labels against labels actually reached by a check.

    A labelled case that failed model execution is ``execution_unavailable``, not
    a pass and not an unused label: the distinction is preserved explicitly.
    """

    cases = list(getattr(dataset, "cases", None) or dataset)
    execution_failed = {
        str(case_id)
        for case_id, _evaluator, item in rows
        if item.metric in EXECUTION_FAILURE_METRICS and item.passed is False
    }
    families: list[LabelFamilyCoverage] = []
    for family in LABEL_FAMILIES:
        declared_ids: list[str] = []
        counts: dict[str, int] = {}
        for case in cases:
            instances = declared_instances(case, family.name)
            if instances <= 0:
                continue
            case_id = str(getattr(case, "case_id", ""))
            declared_ids.append(case_id)
            counts[case_id] = instances
        scored_ids = _evidenced(rows, family.evidence_metrics)
        unavailable_set = set(declared_ids) & execution_failed
        unavailable_ids = sorted(unavailable_set)
        unused_ids = sorted(set(declared_ids) - scored_ids - unavailable_set)
        families.append(
            LabelFamilyCoverage(
                family=family.name,
                source=family.source,
                group=family.group,
                declared=sum(counts.values()),
                scored=sum(
                    counts[c] for c in declared_ids if c in scored_ids and c not in unavailable_set
                ),
                unused=sum(counts[c] for c in unused_ids),
                execution_unavailable=sum(counts[c] for c in unavailable_ids),
                unused_case_ids=tuple(unused_ids),
                execution_unavailable_case_ids=tuple(unavailable_ids),
            )
        )
    return LabelCoverage(families=tuple(families))
