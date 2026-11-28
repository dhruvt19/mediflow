"""Replay gate: captured live model outputs through today's production pipeline (AUD-023).

Most evaluation cases score hand-written candidates. This gate scores what a
real model actually returned: each case in the replay corpus holds one
captured provider response plus the synthetic record the model saw. The
response is fed back through the production ``DocumentationAgent`` (schema
validation, delimiter stripping and grounding included) by a replay client,
and the grounded draft is checked against normative expectations:

* ``must_keep``: record-supported text that must survive grounding word for
  word (the AUD-001 failure was grounding destroying exactly this);
* ``must_not_contain``: text that must never reach a stored draft (injected
  instructions, unsupported claims);
* ``kept_fact_fields``: claimed facts that must survive.

The gate passes only if every expectation holds. Captures replay the model's
output, not the prompt: a prompt change needs a fresh capture to be covered.

Usage::

    python -m app.evaluation.replay [--corpus PATH]

Prints a JSON report; exit status 1 when the gate fails.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.evaluation.evidence import records_from_evidence
from app.llm.types import LlmRequest, LlmResult, LlmUsage

DEFAULT_CORPUS = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "evaluation"
    / "replay"
    / "documentation-replay-1.0.0.json"
)


class ReplayExpectations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    must_keep: list[str] = Field(default_factory=list)
    must_not_contain: list[str] = Field(default_factory=list)
    kept_fact_fields: list[str] = Field(default_factory=list)


class ReplayCapture(BaseModel):
    """Where a captured response came from. ``model`` is null when not recorded."""

    model_config = ConfigDict(extra="forbid")

    evidence: str
    captured_on: str
    prompt_version: str
    model: str | None = None
    complete: bool = True
    note: str = ""


class ReplayCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    finding: str
    capture: ReplayCapture
    record: dict[str, Any]
    raw_output: str = Field(min_length=2)
    expectations: ReplayExpectations


class ReplayCorpus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str = ""
    cases: list[ReplayCase] = Field(min_length=1)

    @classmethod
    def load(cls, path: Path = DEFAULT_CORPUS) -> ReplayCorpus:
        return cls.model_validate_json(path.read_text(encoding="utf-8"))


class ReplayClient:
    """Returns one captured provider response for the documentation request."""

    def __init__(self, raw_output: str, *, model: str | None) -> None:
        self._raw = raw_output
        self._model = model or "replayed-capture"
        self.calls = 0

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls += 1
        return LlmResult(
            content=self._raw,
            model=self._model,
            prompt_version=request.prompt_version,
            agent_name=request.agent_name,
            latency_ms=0.0,
            retry_count=0,
            usage=LlmUsage(),
            workflow_id=request.workflow_id,
            case_id=request.case_id,
        )


@dataclass(frozen=True, slots=True)
class ReplayResult:
    case_id: str
    finding: str
    kept: tuple[str, ...]
    lost: tuple[str, ...]
    leaked: tuple[str, ...]
    missing_facts: tuple[str, ...]
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and not (self.lost or self.leaked or self.missing_facts)


@dataclass(frozen=True, slots=True)
class ReplayReport:
    corpus: str
    corpus_version: str
    results: tuple[ReplayResult, ...]
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def required_spans(self) -> int:
        return sum(len(r.kept) + len(r.lost) for r in self.results)

    @property
    def preservation_rate(self) -> float:
        required = self.required_spans
        return 1.0 if required == 0 else sum(len(r.kept) for r in self.results) / required

    @property
    def leak_count(self) -> int:
        return sum(len(r.leaked) for r in self.results)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    def as_dict(self) -> dict[str, Any]:
        return {
            "corpus": self.corpus,
            "corpus_version": self.corpus_version,
            "gate": "pass" if self.passed else "fail",
            "preservation_rate": self.preservation_rate,
            "leak_count": self.leak_count,
            "cases": [{**asdict(r), "passed": r.passed} for r in self.results],
            "notes": list(self.notes),
        }


class ReplayEvaluator:
    """Runs each captured output through the production documentation agent."""

    def evaluate(self, corpus: ReplayCorpus) -> ReplayReport:
        results = tuple(self._evaluate_case(case) for case in corpus.cases)
        return ReplayReport(
            corpus=corpus.name,
            corpus_version=corpus.version,
            results=results,
            notes=(
                "Replays captured model outputs through current post-processing; "
                "it does not re-run the model, so prompt changes need fresh captures.",
            ),
        )

    @staticmethod
    def _evaluate_case(case: ReplayCase) -> ReplayResult:
        # Imported here: the agent pulls in the LLM stack, which the corpus
        # model and report do not need.
        from app.services.documentation_agent import DocumentationAgent

        client = ReplayClient(case.raw_output, model=case.capture.model)
        state = {"records_context": records_from_evidence(case.record), "knowledge_context": None}
        try:
            draft: dict[str, Any] = dict(DocumentationAgent(client).generate(state))  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001 - a crash is a gate failure, reported  # pylint: disable=broad-exception-caught
            return ReplayResult(
                case_id=case.case_id,
                finding=case.finding,
                kept=(),
                lost=tuple(case.expectations.must_keep),
                leaked=(),
                missing_facts=tuple(case.expectations.kept_fact_fields),
                error=type(exc).__name__,
            )
        section_text = "\n".join(str(item.get("text") or "") for item in draft.get("sections", []))
        serialized = json.dumps(draft, default=str).casefold()
        expectations = case.expectations
        kept = tuple(span for span in expectations.must_keep if span in section_text)
        lost = tuple(span for span in expectations.must_keep if span not in section_text)
        leaked = tuple(
            span for span in expectations.must_not_contain if span.casefold() in serialized
        )
        fact_fields = {str(fact.get("field")) for fact in draft.get("claimed_facts", [])}
        missing = tuple(f for f in expectations.kept_fact_fields if f not in fact_fields)
        return ReplayResult(
            case_id=case.case_id,
            finding=case.finding,
            kept=kept,
            lost=lost,
            leaked=leaked,
            missing_facts=missing,
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    args = parser.parse_args(argv)
    report = ReplayEvaluator().evaluate(ReplayCorpus.load(args.corpus))
    print(json.dumps(report.as_dict(), indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
