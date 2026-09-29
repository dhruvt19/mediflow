"""Evaluation infrastructure errors.

These are configuration or execution failures. They are distinct from a
measured quality failure, which is recorded on an evaluation result and
does not raise.
"""

from __future__ import annotations


class EvaluationError(Exception):
    """Base class for evaluation infrastructure failures."""


class DatasetValidationError(EvaluationError):
    """The evaluation dataset is missing, malformed, or internally inconsistent."""


class EvaluationConfigurationError(EvaluationError):
    """Evaluation configuration is missing or rejects the requested run."""


class BaselineMismatchError(EvaluationError):
    """A baseline cannot be compared with the current run.

    ``reason`` carries a typed :class:`ComparabilityReason` so a caller can
    report why without parsing the message.
    """

    def __init__(self, message: str, *, reason: object | None = None) -> None:
        super().__init__(message)
        self.reason = reason


class RepetitionMismatchError(EvaluationError):
    """Repetitions of a stability experiment are not mutually comparable.

    Repeated evaluation is only meaningful when every repetition measures the
    same thing. ``reason`` carries a typed
    :class:`~app.evaluation.provenance.ComparabilityReason`.
    """

    def __init__(self, message: str, *, reason: object | None = None) -> None:
        super().__init__(message)
        self.reason = reason
