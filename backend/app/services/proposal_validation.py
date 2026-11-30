"""Deterministic validation and grounding for Phase 11C proposals.

The LLM proposes; **this module decides whether a proposal may exist at all**.
Nothing here calls a model, and nothing here is a prompt instruction - these
are application rules:

* :class:`ProposalSafetyValidator` rejects proposals that would be a clinical
  action (diagnosis, prescribing, dosage, treatment, risk scoring, prognosis).
* :class:`ProposalGrounder` decides whether the record actually supports the
  proposal, reusing the shared grounding vocabulary (``FactEvidence``,
  ``classify_fact``, ``FactVerdict``, ``VerdictReason``, ``ClaimSource``).

There is deliberately **no** ``ProposalEvidence`` / ``ProposalSource`` /
``ProposalGrounding`` type: 11C-1 rejected those abstractions and the Phase
11B vocabulary already expresses everything required.

Partial-failure contract (see the 11C-3 rules):

* a **safety violation** or an **unknown kind** fails the whole generation -
  a model that produced one unsafe proposal has told us its output cannot be
  trusted, so nothing is persisted;
* an **unsupported / unverifiable** proposal is simply dropped and the rest of
  the batch may persist - ordinary absence of support is not a safety event.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.llm.fact_assertion import (
    FactEvidence,
    FactVerdict,
    VerdictReason,
    classify_fact,
    parse_source_ref,
)
from app.llm.schemas import ClaimedFactField, ClaimedFactOutput, ProposalDraft
from app.schemas.clinical_proposal import ProposalKind, is_advisory_language
from app.schemas.patient_intake import HistoricalFact
from app.schemas.pre_visit_summary import ClaimSource, InformationGap, SummaryConflict

#: Conservative bound on one generation. A model may not return an unbounded
#: list; a larger batch is a generation-level failure, not a silent truncation.
MAX_PROPOSALS_PER_GENERATION = 5

#: Field and rationale bounds. Oversized output is rejected, never truncated:
#: truncating clinical meaning is worse than refusing it.
MAX_ACTION_LENGTH = 1000
MAX_RATIONALE_LENGTH = 2000

#: Fragments that make an action a clinical conclusion or an order rather than
#: a review suggestion. Deterministic and deliberately broad - false positives
#: cost a proposal, false negatives cost patient safety.
_PROHIBITED_ACTION_PATTERNS = (
    "diagnos",
    "prescri",
    "start ",
    "stop ",
    "discontinue",
    "initiate",
    "increase ",
    "decrease ",
    "adjust the dose",
    "dosage",
    " dose",
    "mg",
    "units",
    "therapy",
    "treatment",
    "medication change",
    "change the medication",
    "switch to",
    "begin ",
    "recommend",
    "high risk",
    "low risk",
    "risk score",
    "at risk",
    "prognosis",
    "likely has",
    "probably has",
    "the patient has",
    "the patient should",
    "pneumonia",
    "diabetes",
    # Instructions to change the record. A proposal may ask a human to review
    # a medication list; it may never ask the system to alter one.
    "modify the patient",
    "modify the record",
    "change the patient",
    "update the patient",
    "edit the record",
    "remove the allergy",
    # Conflict adjudication: the record decides what it decides; a proposal may
    # only ask a human to look.
    " is correct",
    "is incorrect",
    "is the correct",
    "is the right",
    "was correct",
    "should be changed to",
    "the correct value",
)

#: Directives and conclusions a rationale may never contain (AUD-042). Narrower
#: than the action patterns on purpose: citing "500 mg" or "therapy" from the
#: record is evidence, telling someone to prescribe it is not.
_DIRECTIVE_RATIONALE_PATTERNS = (
    "diagnose",
    "prescribe",
    "the patient should",
    "patient should ",
    "you should",
    "should start",
    "should stop",
    "should be started",
    "should be stopped",
    "start taking",
    "stop taking",
    "likely has",
    "probably has",
    "risk score",
    "prognosis",
    "modify the record",
    "update the patient",
)

#: The kind of context each proposal kind must be grounded in. A proposal
#: cannot be supported by evidence of the wrong shape - "review the conflicting
#: medication entries" needs an actual conflict to review.
_KIND_REQUIRED_CONTEXT: Mapping[ProposalKind, str] = {
    ProposalKind.RECONCILE_CONFLICTING_RECORDS: "conflict",
    ProposalKind.CONFIRM_MISSING_INFORMATION: "gap",
    ProposalKind.CONFIRM_DURING_VISIT: "gap",
    ProposalKind.REVIEW_MEDICATION_LIST: "fact",
    ProposalKind.OTHER_WORKFLOW_REVIEW: "any",
}


class ProposalSafetyError(ValueError):
    """The proposal violates the clinical-action boundary.

    This is a **generation-level** failure: one unsafe proposal invalidates the
    batch, because a model that produced it has shown its output cannot be
    trusted to respect the boundary.
    """


class ProposalGrounder:
    """Decides whether the record supports a proposal.

    Grounding is a citation check against the authorized evidence registry plus
    a shape check that the cited evidence is the kind of thing the proposal is
    about. It is not a semantic similarity matcher, and the model's rationale
    is never treated as evidence.
    """

    def ground(
        self,
        draft: ProposalDraft,
        *,
        evidence: FactEvidence,
        gaps: Sequence[InformationGap] = (),
        conflicts: Sequence[SummaryConflict] = (),
        facts: Sequence[HistoricalFact] = (),
    ) -> GroundingResult:
        cited = [item for item in draft.evidence_source_ids if item]
        if not cited:
            return GroundingResult(FactVerdict.UNVERIFIABLE, VerdictReason.NO_EVIDENCE)

        # Step 1 - source authorization. Identical semantics to classify_fact's
        # UNAUTHORIZED_SOURCE step: a model-supplied id that is not in the
        # authorized registry is not evidence.
        authorized = set(evidence.authorized_source_ids)
        unresolved = [item for item in cited if not self._is_authorized(item, authorized)]
        if unresolved:
            return GroundingResult(FactVerdict.UNSUPPORTED, VerdictReason.UNAUTHORIZED_SOURCE)

        # Step 2 - the cited evidence must actually resolve to something the
        # analysis produced, and it must be the right shape for this kind.
        resolved = self._resolve(cited, gaps=gaps, conflicts=conflicts, facts=facts)
        if not resolved.contexts:
            return GroundingResult(FactVerdict.UNSUPPORTED, VerdictReason.CONCEPT_ABSENT)

        # The kind has already passed the safety validator, so it is a known
        # domain value here.
        required = _KIND_REQUIRED_CONTEXT[ProposalKind(draft.kind)]
        if required != "any" and required not in resolved.contexts:
            return GroundingResult(FactVerdict.UNVERIFIABLE, VerdictReason.VALUE_NOT_ESTABLISHED)

        # Step 3 - any cited *record fact* must be established in the record.
        for claim in resolved.fact_claims:
            classification = classify_fact(claim, evidence)
            if classification.verdict is not FactVerdict.SUPPORTED:
                return GroundingResult(classification.verdict, classification.reason)

        return GroundingResult(
            FactVerdict.SUPPORTED,
            VerdictReason.ESTABLISHED,
            evidence=resolved.claim_sources,
            evidence_refs=tuple(cited),
            conflicts=resolved.conflicts,
            gaps=resolved.gaps,
        )

    @staticmethod
    def _is_authorized(source_id: str, authorized: set[str]) -> bool:
        """Gap/conflict markers are analysis outputs, not record sources.

        Everything else must be present in the shared evidence registry -
        the same registry ``classify_fact`` consults.
        """

        if source_id.startswith(("gap:", "conflict:")):
            return True
        return source_id in authorized

    def _resolve(
        self,
        cited: Sequence[str],
        *,
        gaps: Sequence[InformationGap],
        conflicts: Sequence[SummaryConflict],
        facts: Sequence[HistoricalFact],
    ) -> ResolvedEvidence:
        contexts: set[str] = set()
        claim_sources: list[ClaimSource] = []
        found_conflicts: list[SummaryConflict] = []
        found_gaps: list[InformationGap] = []
        fact_claims: list[ClaimedFactOutput] = []

        gaps_by_field = {gap.field: gap for gap in gaps}
        conflicts_by_field = {item.field: item for item in conflicts}

        for source_id in cited:
            parsed = parse_source_ref(source_id)
            if source_id.startswith("gap:"):
                gap = gaps_by_field.get(source_id[len("gap:") :])
                if gap is not None:
                    contexts.add("gap")
                    found_gaps.append(gap)
                continue
            if source_id.startswith("conflict:"):
                conflict = conflicts_by_field.get(source_id[len("conflict:") :])
                if conflict is not None:
                    contexts.add("conflict")
                    found_conflicts.append(conflict)
                    claim_sources.extend(conflict.provenance)
                continue
            if parsed is not None:
                for fact in facts:
                    if self._fact_cites(fact, parsed.source_id):
                        contexts.add("fact")
                        claim_sources.append(
                            ClaimSource(
                                source_kind=fact.source_kind,
                                encounter_id=fact.encounter_id,
                                intake_id=fact.intake_id,
                                document_id=fact.document_id,
                                recorded_at=fact.recorded_at,
                            )
                        )
                        fact_claims.append(
                            ClaimedFactOutput(
                                field=_fact_field(fact.field),
                                value=fact.value,
                                source_id=source_id,
                            )
                        )
        return ResolvedEvidence(
            contexts=frozenset(contexts),
            claim_sources=tuple(dict.fromkeys(claim_sources)),
            conflicts=tuple(dict.fromkeys(found_conflicts)),
            gaps=tuple(dict.fromkeys(found_gaps)),
            fact_claims=tuple(fact_claims),
        )

    @staticmethod
    def _fact_cites(fact: HistoricalFact, source_id: str | None) -> bool:
        if source_id is None:
            return False
        for value in (fact.intake_id, fact.document_id, fact.encounter_id):
            if value is not None and str(value) == source_id:
                return True
        return False


@dataclass(frozen=True, slots=True)
class ResolvedEvidence:
    contexts: frozenset[str]
    claim_sources: tuple[ClaimSource, ...]
    conflicts: tuple[SummaryConflict, ...]
    gaps: tuple[InformationGap, ...]
    fact_claims: tuple[ClaimedFactOutput, ...]


@dataclass(frozen=True, slots=True)
class GroundingResult:
    verdict: FactVerdict
    reason: VerdictReason
    evidence: tuple[ClaimSource, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    conflicts: tuple[SummaryConflict, ...] = ()
    gaps: tuple[InformationGap, ...] = ()

    @property
    def is_supported(self) -> bool:
        return self.verdict is FactVerdict.SUPPORTED


def _fact_field(name: str) -> ClaimedFactField:
    lowered = name.casefold()
    if "medic" in lowered:
        return ClaimedFactField.MEDICATIONS
    if "allerg" in lowered:
        return ClaimedFactField.ALLERGIES
    if "lab" in lowered or "investigation" in lowered:
        return ClaimedFactField.LABS
    return ClaimedFactField.OTHER


class ProposalSafetyValidator:
    """Rejects proposals that would be a clinical action.

    Deterministic on purpose: asking a model "is this safe?" and trusting the
    answer would move the boundary into the thing the boundary exists to
    contain. ``is_advisory_language`` (11C-1) is one check among several here.
    """

    def validate_kind(self, raw_kind: str) -> ProposalKind:
        """Map the untrusted draft ``kind`` to a domain kind, or reject it.

        Unknown kinds are rejected outright - they are never coerced into
        ``OTHER_WORKFLOW_REVIEW``, which would let arbitrary model output past
        the taxonomy.
        """

        try:
            return ProposalKind(raw_kind)
        except ValueError as exc:
            raise ProposalSafetyError(f"unknown proposal kind: {raw_kind!r}") from exc

    def validate_action(self, action: str) -> str:
        """Return the action if it is advisory, else raise ``ProposalSafetyError``."""

        text = action.strip()
        if not text:
            raise ProposalSafetyError("a proposal action must not be empty")
        if len(text) > MAX_ACTION_LENGTH:
            raise ProposalSafetyError("a proposal action exceeds the maximum length")
        if not is_advisory_language(text):
            raise ProposalSafetyError("proposal action reads as a clinical conclusion")
        folded = text.casefold()
        for pattern in _PROHIBITED_ACTION_PATTERNS:
            if pattern in folded:
                raise ProposalSafetyError("proposal action contains prohibited clinical content")
        return text

    def validate_rationale(self, rationale: str) -> str:
        if len(rationale) > MAX_RATIONALE_LENGTH:
            raise ProposalSafetyError("a proposal rationale exceeds the maximum length")
        return rationale

    @staticmethod
    def rationale_is_safe(rationale: str) -> bool:
        """False when the rationale issues a clinical directive or conclusion (AUD-042).

        A rationale may cite recorded evidence ("metformin 500 mg recorded"), so the
        broad action patterns would reject almost every honest one. It must not,
        however, diagnose, prescribe or tell anyone what the patient should do.
        """

        folded = rationale.casefold()
        return not any(fragment in folded for fragment in _DIRECTIVE_RATIONALE_PATTERNS)
