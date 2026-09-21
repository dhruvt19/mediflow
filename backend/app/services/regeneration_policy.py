"""Server-side bound on AI documentation regeneration attempts."""

from __future__ import annotations

from app.core.exceptions import WorkflowRegenerationLimitReachedError


class RegenerationPolicy:
    """Enforces ``MAX_REGENERATION_ATTEMPTS`` independently of the client."""

    def __init__(self, max_attempts: int) -> None:
        self._max_attempts = max_attempts

    @property
    def max_attempts(self) -> int:
        return self._max_attempts

    def ensure_can_regenerate(self, current_attempt: int) -> None:
        if current_attempt >= self._max_attempts:
            raise WorkflowRegenerationLimitReachedError()
