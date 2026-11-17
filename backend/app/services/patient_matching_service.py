"""Patient matching business logic (Phase 11A capability 1).

Deterministic identity resolution against existing ``Patient`` rows. The
matcher never guesses: it reports ``MATCHED`` only when **both** a strong
identifier and the demographic identity agree for exactly one patient.

Safety rule (non-negotiable): a single weak attribute can never identify a
patient. Name alone, or name plus date of birth, yields ``AMBIGUOUS`` or
``NEW`` - never ``MATCHED`` - so a dangerous false-positive identity match
cannot happen by construction.

No score is exposed to callers. The result carries the matched and
mismatched identifiers so a human can resolve an ambiguous case from
evidence rather than from an unexplained number.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.identity_normalization import (
    canonical_email,
    canonical_last_name,
    canonical_phone,
)
from app.models.patient import Patient
from app.repositories.patient_repository import PatientRepository
from app.schemas.patient_intake import (
    PatientIdentity,
    PatientMatchCandidate,
    PatientMatchResult,
    PatientMatchStatus,
)

#: Strong identifiers. An exact match on one of these, together with the
#: demographic identity, is what makes a match safe to act on.
_STRONG_IDENTIFIERS = frozenset({"phone_number", "email"})


@dataclass(frozen=True, slots=True)
class _Comparison:
    """Evidence for one candidate patient. Internal to the matcher."""

    matched: tuple[str, ...]
    mismatched: tuple[str, ...]

    @property
    def strong(self) -> bool:
        return any(name in self.matched for name in _STRONG_IDENTIFIERS)

    @property
    def demographic_identity(self) -> bool:
        return "last_name" in self.matched and "date_of_birth" in self.matched

    @property
    def confirmed(self) -> bool:
        return self.strong and self.demographic_identity


class PatientMatchingService:
    """Resolve a set of supplied identifiers against existing patients."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._patients = PatientRepository(session)

    def find_confirmed_duplicates(self, identity: PatientIdentity) -> list[Patient]:
        """Up to two patients this identity **is**, not merely resembles.

        A candidate is a confirmed duplicate only when a strong identifier
        *and* the demographic identity both agree. A relative who merely shares
        a household phone is not a duplicate and must never block registration,
        so the coarse ``AMBIGUOUS`` status is deliberately not used here.

        Callers that mutate identity must hold the canonical-identity advisory
        lock before calling this, or the result is racy.
        """

        candidates = self._patients.find_confirmed_identity_candidates(
            last_name=canonical_last_name(identity.last_name),
            date_of_birth=identity.date_of_birth,
            phone_number=canonical_phone(identity.phone_number),
            email=canonical_email(identity.email),
        )
        return [patient for patient in candidates if self._compare(patient, identity).confirmed]

    def identify(self, identity: PatientIdentity) -> PatientMatchResult:
        candidates = self._patients.find_identity_candidates(
            last_name=canonical_last_name(identity.last_name),
            date_of_birth=identity.date_of_birth,
            phone_number=canonical_phone(identity.phone_number),
            email=canonical_email(identity.email),
        )
        if not candidates:
            return PatientMatchResult(
                status=PatientMatchStatus.NEW,
                reason="No existing patient matched any strong identifier or demographic identity.",
            )

        compared = [(patient, self._compare(patient, identity)) for patient in candidates]
        confirmed = [(patient, ev) for patient, ev in compared if ev.confirmed]

        if len(confirmed) == 1 and len(compared) == 1:
            patient, evidence = confirmed[0]
            return PatientMatchResult(
                status=PatientMatchStatus.MATCHED,
                candidates=(self._candidate(patient, evidence),),
                reason="Exactly one patient matches a strong identifier and demographic identity.",
            )

        if len(confirmed) > 1:
            return PatientMatchResult(
                status=PatientMatchStatus.AMBIGUOUS,
                candidates=tuple(self._candidate(p, e) for p, e in confirmed),
                reason="More than one patient matches the supplied identifiers.",
            )

        # No single patient carries both identifier classes: the identifiers
        # disagree (for example the phone belongs to one patient while the
        # name and date of birth belong to another), or the match is only
        # partial. A human must resolve this before intake continues.
        return PatientMatchResult(
            status=PatientMatchStatus.AMBIGUOUS,
            candidates=tuple(self._candidate(p, e) for p, e in compared),
            reason=(
                "Supplied identifiers match more than one existing patient, or match "
                "inconsistently. Manual resolution is required before intake continues."
            ),
        )

    def _compare(self, patient: Patient, identity: PatientIdentity) -> _Comparison:
        matched: list[str] = []
        mismatched: list[str] = []

        def record(name: str, agrees: bool) -> None:
            (matched if agrees else mismatched).append(name)

        if canonical_phone(identity.phone_number):
            record(
                "phone_number",
                canonical_phone(patient.phone_number) == canonical_phone(identity.phone_number),
            )
        if canonical_email(identity.email):
            record(
                "email",
                canonical_email(patient.email) == canonical_email(identity.email),
            )
        if identity.date_of_birth is not None:
            record("date_of_birth", patient.date_of_birth == identity.date_of_birth)
        if identity.last_name:
            record(
                "last_name",
                canonical_last_name(patient.last_name) == canonical_last_name(identity.last_name),
            )

        return _Comparison(matched=tuple(matched), mismatched=tuple(mismatched))

    @staticmethod
    def _candidate(patient: Patient, evidence: _Comparison) -> PatientMatchCandidate:
        return PatientMatchCandidate(
            patient_id=patient.id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            matched_identifiers=evidence.matched,
            mismatched_identifiers=evidence.mismatched,
        )
