"""Space synthetic requests to respect the observed free test-account rate tier."""

import time
from collections.abc import Callable

from app.llm.client import LlmClient
from app.llm.types import LlmRequest, LlmResult


class RequestSchedule:
    """Use start-to-start spacing; idle arrival time is distinct from response latency."""

    def __init__(
        self,
        interval: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if interval <= 0:
            raise ValueError("A positive request interval is required")
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self.previous: float | None = None

    def wait(self) -> None:
        """Sleep only the remaining arrival interval, including prior execution time."""
        if self.previous is not None:
            remaining = self.previous + self.interval - self.clock()
            if remaining > 0:
                self.sleep(remaining)
        self.previous = self.clock()


class PacedModelClient:
    """Preserve actual provider execution and charging while spacing regression cases."""

    def __init__(self, client: LlmClient, schedule: RequestSchedule) -> None:
        self.client = client
        self.schedule = schedule
        self.model_name = client.model_name

    def complete(self, request: LlmRequest) -> LlmResult:
        """Every retry remains an actual charged dispatch through the wrapped client."""
        self.schedule.wait()
        return self.client.complete(request)
