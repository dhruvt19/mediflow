"""Conservative per-attempt limits for an explicitly approved live release run.

This module does not enable a provider, initialize a quota store or grant approval.
The collector must first verify owner/account/source approval and normal admission.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict

from app.core.traffic import TrafficUnavailable
from app.llm.client import LlmClient
from app.llm.types import LlmRequest, LlmResult
from phase12_e2e.release_ledger import ReleaseBudgetLedger
from phase12_e2e.release_limits import ReleaseLimits


class ReleaseBudgetExceeded(RuntimeError):
    """A live attempt was refused before dispatch; exhaustion never becomes PASS."""


class BudgetedReleaseClient:
    """Reserve every retry in advance and retain ambiguous/failed attempt charges."""

    def __init__(
        self,
        inner: LlmClient,
        limits: ReleaseLimits,
        *,
        clock: Callable[[], float] = time.monotonic,
        ledger: ReleaseBudgetLedger | None = None,
        admission: Callable[[], bool] | None = None,
    ) -> None:
        if inner.model_name != limits.model:
            raise ValueError("Provider model differs from the approved budget")
        self.inner = inner
        self.limits = limits
        self.model_name = inner.model_name
        self.clock = clock
        self.started = clock()
        self.ledger = ledger
        self.admission = admission
        self.records: list[dict[str, object]] = []
        self.tokens_reserved = 0
        self.microusd_reserved = 0

    def complete(self, request: LlmRequest) -> LlmResult:
        """Budget accounting wraps, and never replaces, the normal provider client."""
        if self.admission is not None and not self.admission():
            raise TrafficUnavailable()
        size = len(request.system_prompt.encode("utf-8")) + len(request.user_prompt.encode("utf-8"))
        if request.output_schema is not None:
            size += len(json.dumps(request.output_schema, ensure_ascii=False).encode("utf-8"))
        prompt_reserve = size + 512
        tokens = prompt_reserve + self.limits.output_tokens
        cost = (
            prompt_reserve * self.limits.input_microusd_per_million
            + self.limits.output_tokens * self.limits.output_microusd_per_million
            + 999_999
        ) // 1_000_000
        if (
            self.clock() - self.started >= self.limits.deadline_seconds
            or len(self.records) >= self.limits.attempts
            or size > self.limits.prompt_bytes
            or self.tokens_reserved + tokens > self.limits.reserved_tokens
            or self.microusd_reserved + cost > self.limits.cost_microusd
        ):
            raise ReleaseBudgetExceeded("Release attempt exceeds approved execution bounds")
        self.tokens_reserved += tokens
        self.microusd_reserved += cost
        reservation = self.ledger.reserve(request.case_id, tokens, cost) if self.ledger else None
        record: dict[str, object] = {
            "case_id": request.case_id,
            "reserved_tokens": tokens,
            "reserved_microusd": cost,
            "outcome": "failed_or_uncertain",
        }
        self.records.append(record)
        start = self.clock()
        try:
            result = self.inner.complete(request)
            if result.model != self.model_name:
                raise ValueError("Observed provider model differs from the approved model")
            record.update(outcome="response_received", usage=asdict(result.usage))
            if self.ledger is not None and reservation is not None:
                self.ledger.received(reservation)
            return result
        finally:
            record["complete_response_elapsed_ms"] = (self.clock() - start) * 1000
