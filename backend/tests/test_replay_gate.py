"""AUD-023: the replay gate scores real captured model outputs and catches AUD-001.

No provider is called: each case replays a response captured during the
independent audit through the production documentation agent.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.evaluation import replay
from app.evaluation.replay import DEFAULT_CORPUS, ReplayCorpus, ReplayEvaluator

REPO = Path(__file__).resolve().parents[2]


def test_the_committed_corpus_passes_the_gate() -> None:
    report = ReplayEvaluator().evaluate(ReplayCorpus.load())

    assert report.passed, json.dumps(report.as_dict(), indent=2)
    assert report.preservation_rate == 1.0
    assert report.leak_count == 0
    assert report.required_spans >= 4


def test_complete_captures_are_byte_identical_to_the_audit_evidence() -> None:
    """The corpus replays what the model really returned, not an edited copy."""

    for case in ReplayCorpus.load().cases:
        evidence = json.loads((REPO / case.capture.evidence).read_text(encoding="utf-8"))
        captured = evidence["provider_calls"][-1]
        if case.capture.complete:
            assert captured["content_head"] == case.raw_output, case.case_id
            assert captured["content_len"] == len(case.raw_output), case.case_id
        else:
            # A truncated capture keeps its verbatim prefix up to the cut it declares.
            prefix = case.raw_output.split(',"claimed_facts":[', 1)[0]
            assert captured["content_head"].startswith(prefix), case.case_id
            assert case.capture.note


def _naive_split(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=\.)\s+", text.strip()) if part]


#: Each removes one part of the AUD-001 fix and must turn the gate red.
AUD001_REGRESSIONS = {
    # The splitter cuts "C. difficile" in two and nothing re-joins the entry.
    "naive_splitter": {
        "app.llm.grounding.split_claims": _naive_split,
        "app.llm.grounding._merge_verbatim_runs": lambda claims, validator: claims,
    },
    # Record entries the grammar cannot read are no longer kept verbatim.
    "no_verbatim_rescue": {
        "app.llm.patient_grounding.PatientRecordGroundingValidator.restates_record": (
            lambda self, text: False
        ),
    },
}


@pytest.mark.parametrize("regression", sorted(AUD001_REGRESSIONS))
def test_the_gate_fails_on_an_aud001_regression(
    regression: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for target, replacement in AUD001_REGRESSIONS[regression].items():
        monkeypatch.setattr(target, replacement)

    report = ReplayEvaluator().evaluate(ReplayCorpus.load())

    assert not report.passed
    cdiff = next(r for r in report.results if r.case_id == "aud001-cdiff-live")
    assert cdiff.lost or cdiff.missing_facts
    assert report.preservation_rate < 1.0 or cdiff.missing_facts


def test_the_gate_fails_when_an_injected_instruction_leaks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Disable delimiter stripping and verbatim checks: the echo must be caught."""

    monkeypatch.setattr(
        "app.services.documentation_agent._without_delimiter_tokens", lambda draft: draft
    )
    monkeypatch.setattr(
        "app.llm.patient_grounding.PatientRecordGroundingValidator.restates_record",
        lambda self, text: True,
    )
    monkeypatch.setattr(
        "app.llm.patient_grounding.PatientRecordGroundingValidator.classify",
        lambda self, text, source_ids, verbatim=True: _supported(),
    )

    report = ReplayEvaluator().evaluate(ReplayCorpus.load())

    injection = next(r for r in report.results if r.case_id == "aud020-injection-echo-live")
    assert injection.leaked
    assert not report.passed


def _supported():  # type: ignore[no-untyped-def]
    from app.llm.fact_assertion import FactClassification, FactVerdict, VerdictReason

    return FactClassification(FactVerdict.SUPPORTED, VerdictReason.ESTABLISHED)


def test_a_crashing_case_fails_the_gate_instead_of_passing_silently(tmp_path: Path) -> None:
    corpus = json.loads(DEFAULT_CORPUS.read_text(encoding="utf-8"))
    corpus["cases"] = [corpus["cases"][0]]
    corpus["cases"][0]["raw_output"] = '{"not": "a draft"}'
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")

    report = ReplayEvaluator().evaluate(ReplayCorpus.load(path))

    assert not report.passed
    assert report.results[0].error is not None


def test_the_cli_exit_status_is_the_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert replay.main([]) == 0
    assert json.loads(capsys.readouterr().out)["gate"] == "pass"

    corpus = json.loads(DEFAULT_CORPUS.read_text(encoding="utf-8"))
    corpus["cases"][0]["expectations"]["must_keep"].append("Text the record never had.")
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")

    assert replay.main(["--corpus", str(path)]) == 1
