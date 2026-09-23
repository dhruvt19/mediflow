"""In-process MCP counters.

These live on the runtime instance. They are not a Prometheus client and
they are not process-global, so two runtimes cannot share a tally.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class McpMetricsSnapshot:
    mcp_tool_calls_total: int
    mcp_tool_failures_total: int
    mcp_tool_denied_total: int
    mcp_tool_latency_ms_total: int


class McpMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._calls = 0
        self._failures = 0
        self._denied = 0
        self._latency_ms = 0

    def record(self, *, denied: bool, failed: bool, latency_ms: int) -> None:
        with self._lock:
            self._calls += 1
            self._latency_ms += latency_ms
            if denied:
                self._denied += 1
            elif failed:
                self._failures += 1

    def snapshot(self) -> McpMetricsSnapshot:
        with self._lock:
            return McpMetricsSnapshot(
                mcp_tool_calls_total=self._calls,
                mcp_tool_failures_total=self._failures,
                mcp_tool_denied_total=self._denied,
                mcp_tool_latency_ms_total=self._latency_ms,
            )
