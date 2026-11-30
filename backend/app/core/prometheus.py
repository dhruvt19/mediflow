"""Prometheus text exposition of this process's telemetry (AUD-028).

Renders the closed-vocabulary operation series from
:mod:`app.core.observability` plus the HTTP request series as Prometheus text
format 0.0.4, with real histograms so p95 latency and 5xx rates can be computed
by Prometheus. Labels are only route *templates*, methods, status classes and
the closed operation vocabulary: never ids, query strings or free text.

Counters are per process and reset on restart; Prometheus ``rate()`` handles
resets, and each replica is scraped as its own target.
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping

from app.core.observability import (
    DURATION_BUCKETS_MS,
    HttpRequestMetrics,
    OperationalMetrics,
    http_metrics,
    metrics,
)

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
_PROCESS_STARTED = time.time()


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(pairs: Mapping[str, str]) -> str:
    if not pairs:
        return ""
    return "{" + ",".join(f'{key}="{_escape(value)}"' for key, value in pairs.items()) + "}"


def _seconds(milliseconds: float) -> str:
    return repr(round(milliseconds / 1000, 6))


class PrometheusExposition:
    """Builds one scrape's text from the in-process registries."""

    def __init__(
        self,
        operations: OperationalMetrics | None = None,
        http: HttpRequestMetrics | None = None,
    ) -> None:
        self._operations = operations or metrics
        self._http = http or http_metrics

    def render(self) -> str:
        lines: list[str] = [
            "# HELP mediflow_process_start_time_seconds Start time of this API process.",
            "# TYPE mediflow_process_start_time_seconds gauge",
            f"mediflow_process_start_time_seconds {_PROCESS_STARTED:.3f}",
        ]
        lines.extend(self._operation_lines())
        lines.extend(self._http_lines())
        return "\n".join(lines) + "\n"

    def _operation_lines(self) -> Iterable[str]:
        snapshot = self._operations.snapshot()
        histograms = self._operations.histogram_snapshot()
        yield "# HELP mediflow_operation_total Instrumented operations by outcome and category."
        yield "# TYPE mediflow_operation_total counter"
        for (operation, outcome, category), measurement in sorted(snapshot.items()):
            labels = _labels({"operation": operation, "outcome": outcome, "category": category})
            yield f"mediflow_operation_total{labels} {measurement.count}"
        yield "# HELP mediflow_operation_duration_seconds Duration of instrumented operations."
        yield "# TYPE mediflow_operation_duration_seconds histogram"
        for (operation, outcome, category), counts in sorted(histograms.items()):
            base = {"operation": operation, "outcome": outcome, "category": category}
            measurement = snapshot[(operation, outcome, category)]
            yield from _histogram(
                "mediflow_operation_duration_seconds",
                base,
                counts,
                total_ms=measurement.duration_ms_total,
                count=measurement.count,
            )

    def _http_lines(self) -> Iterable[str]:
        series = self._http.snapshot()
        yield "# HELP mediflow_http_requests_total HTTP requests by route template and status."
        yield "# TYPE mediflow_http_requests_total counter"
        for (method, route, status), entry in sorted(series.items()):
            labels = _labels({"method": method, "route": route, "status": status})
            yield f"mediflow_http_requests_total{labels} {entry.count}"
        yield "# HELP mediflow_http_request_duration_seconds HTTP request duration by route."
        yield "# TYPE mediflow_http_request_duration_seconds histogram"
        for (method, route), duration in sorted(self._http.duration_snapshot().items()):
            yield from _histogram(
                "mediflow_http_request_duration_seconds",
                {"method": method, "route": route},
                duration.buckets,
                total_ms=duration.duration_ms_total,
                count=duration.count,
            )


def _histogram(
    name: str,
    base: Mapping[str, str],
    counts: tuple[int, ...],
    *,
    total_ms: float,
    count: int,
) -> Iterable[str]:
    cumulative = 0
    for bound, bucket in zip(DURATION_BUCKETS_MS, counts, strict=False):
        cumulative += bucket
        yield f"{name}_bucket{_labels({**base, 'le': _seconds(bound)})} {cumulative}"
    yield f"{name}_bucket{_labels({**base, 'le': '+Inf'})} {count}"
    yield f"{name}_sum{_labels(base)} {_seconds(total_ms)}"
    yield f"{name}_count{_labels(base)} {count}"
