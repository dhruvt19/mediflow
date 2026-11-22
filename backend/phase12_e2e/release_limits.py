"""Immutable ceilings for the owner-approved synthetic release collection."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReleaseLimits:
    """Proposed bounds; activation requires a separately verified owner receipt."""

    model: str
    attempts: int = 72
    prompt_bytes: int = 20_000
    output_tokens: int = 4096
    reserved_tokens: int = 2_000_000
    cost_microusd: int = 1_000_000
    input_microusd_per_million: int = 150_000
    output_microusd_per_million: int = 600_000
    deadline_seconds: int = 1800

    def __post_init__(self) -> None:
        if not self.model or any(
            value <= 0
            for value in (
                self.attempts,
                self.prompt_bytes,
                self.output_tokens,
                self.reserved_tokens,
                self.cost_microusd,
                self.input_microusd_per_million,
                self.output_microusd_per_million,
                self.deadline_seconds,
            )
        ):
            raise ValueError("Release budget limits must be positive and identify a model")
