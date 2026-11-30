"""Recording an interpreted intake answer into interview state (AUD-022, P1-8).

The enforcement point where application code takes ownership of workflow
state: whatever an ``AnswerInterpreter`` returns, only the asked plan field is
written, and nothing outside the allowlisted plan fields ever is.
"""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger
from app.services.intake_questioning import PLAN_FIELDS, InterpretedAnswer

__all__ = ["authoritative_only", "record_interpreted_answer", "recordable_answer"]

logger = get_logger(__name__)

#: Keys that only their own workflow step may write. An ``AnswerInterpreter``
#: can never populate them, whatever it returns. The filter below cannot be the
#: thing that keeps them safe - they are not plan fields - so the invariant is
#: asserted explicitly at import time instead of being relied on silently.
_PROTECTED_STATE_KEYS = frozenset({"demographics", "symptom_intake", "chief_concern"})

if not PLAN_FIELDS.isdisjoint(_PROTECTED_STATE_KEYS):
    raise RuntimeError(
        "PLAN_FIELDS and _PROTECTED_STATE_KEYS overlap: a plan field would also be a "
        f"protected key ({sorted(PLAN_FIELDS & _PROTECTED_STATE_KEYS)}). Decide which "
        "wins before shipping - the answer must never be implicit."
    )


def recordable_answer(
    interpreted: InterpretedAnswer, *, asked_field: str, answer_text: str
) -> InterpretedAnswer:
    """The answer as it may be recorded: for the asked field, never empty.

    Defence in depth (AUD-022): an interpreter that reports a value for a
    different field than the question asked, or none at all, does not get
    to redirect the answer - the patient's own words are recorded against
    the asked field and labelled verbatim.
    """

    if interpreted.field != asked_field or not interpreted.has_value:
        if interpreted.field != asked_field:
            logger.warning(
                "intake interpreter answered a different field; recording verbatim "
                "(asked=%s, returned=%s)",
                asked_field,
                interpreted.field,
            )
        return InterpretedAnswer.verbatim(
            field=asked_field, answer_text=answer_text, mentions=interpreted.mentions
        )
    return interpreted


def record_interpreted_answer(state: dict[str, Any], interpreted: InterpretedAnswer) -> None:
    """Write one answer into interview state (AUD-022).

    Only the asked field is written to ``known_information``, with its
    provenance in ``field_provenance``. Other plan fields the patient
    mentioned go to ``unconfirmed_mentions``: they are shown to the
    interviewer but never complete a field, so the allergy and medication
    questions are still asked even when the patient mentioned them while
    answering something else. Answering a field later confirms it and
    removes its mention.

    Provenance stays on the interview (which the visit links to) rather
    than inside the visit's ``structured_fields``: every grounding and
    drafting consumer iterates those fields as clinical evidence.
    """

    field = interpreted.field
    if field not in PLAN_FIELDS:
        logger.warning("intake answer for a non-plan field was not recorded (field=%s)", field)
        return
    known = dict(state.get("known_information") or {})
    known[field] = interpreted.value
    state["known_information"] = known
    state["field_provenance"] = {
        **dict(state.get("field_provenance") or {}),
        field: interpreted.provenance.value,
    }
    generation = dict(state.get("field_generation") or {})
    if interpreted.generation is not None:
        generation[field] = {
            "provider": interpreted.generation.provider,
            "model": interpreted.generation.model,
            "prompt_version": interpreted.generation.prompt_version,
            "prompt_sha256": interpreted.generation.prompt_sha256,
        }
    else:
        generation.pop(field, None)  # a verbatim answer replaces an earlier extraction
    state["field_generation"] = generation
    mentions = dict(state.get("unconfirmed_mentions") or {})
    mentions.pop(field, None)
    for key, value in authoritative_only(dict(interpreted.mentions)).items():
        if key != field and key not in known:
            mentions[key] = str(value)
    state["unconfirmed_mentions"] = mentions


def authoritative_only(extracted: dict[str, object]) -> dict[str, object]:
    """Drop anything that is not an allowlisted plan field (P1-8).

    This is the enforcement point where application code takes ownership
    of workflow state: even a rogue ``AnswerInterpreter`` cannot write
    ``demographics``, ``status`` or any other key. Protected keys are kept
    out by the allowlist itself - the module-level invariant asserts they
    can never become plan fields.
    """

    dropped = [key for key in extracted if key not in PLAN_FIELDS]
    if dropped:
        logger.warning(
            "intake answer interpreter returned non-plan keys; dropped (keys=%s)",
            sorted(dropped),
        )
    return {key: value for key, value in extracted.items() if key in PLAN_FIELDS}
