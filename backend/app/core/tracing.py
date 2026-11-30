"""OpenTelemetry tracing setup (AUD-028).

Instrumentation everywhere uses the OpenTelemetry *API*, which is a no-op until
a tracer provider is installed. :class:`TracingConfigurator` installs the SDK
provider with an OTLP/HTTP exporter when ``TRACING_ENABLED`` is set.

Privacy: span names are route templates or the closed operation vocabulary,
attributes are methods, status codes, outcomes and categories. Exception
messages are never recorded (they can contain patient data), and incoming
query strings are never attached.
"""

from __future__ import annotations

from collections.abc import Mapping
from threading import Lock

from fastapi.telemetry import TelemetryConfig
from opentelemetry import context, propagate, trace
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

#: FastAPI's built-in telemetry records raw URL paths, query strings (which can
#: hold a patient-name search) and exception messages with stack traces. It is
#: switched off; MediFlow's own server span and metrics carry route templates
#: and closed vocabularies only (app.core.middleware, app.core.observability).
FASTAPI_NATIVE_TELEMETRY_OFF: TelemetryConfig = {"tracing": False, "metrics": False, "logs": False}


class TracingConfigurator:
    """Installs the process-wide tracer provider exactly once."""

    _lock = Lock()
    _provider: TracerProvider | None = None

    @classmethod
    def configure(
        cls, settings: Settings, *, processor: SpanProcessor | None = None
    ) -> TracerProvider | None:
        """Install the SDK provider when tracing is enabled; return it.

        ``processor`` lets tests attach an in-memory exporter instead of OTLP.
        """
        if not settings.tracing_enabled and processor is None:
            return None
        with cls._lock:
            if cls._provider is not None:
                return cls._provider
            provider = TracerProvider(
                resource=Resource.create({SERVICE_NAME: settings.tracing_service_name}),
                sampler=ParentBased(TraceIdRatioBased(settings.tracing_sample_ratio)),
            )
            if processor is None:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                processor = BatchSpanProcessor(
                    OTLPSpanExporter(endpoint=settings.tracing_otlp_endpoint)
                )
            provider.add_span_processor(processor)
            trace.set_tracer_provider(provider)
            cls._provider = provider
            logger.info(
                "Tracing enabled",
                extra={"event": "tracing.enabled", "operation": "api.request"},
            )
            return provider

    @classmethod
    def shutdown(cls) -> None:
        with cls._lock:
            if cls._provider is not None:
                cls._provider.shutdown()


def extract_parent(headers: Mapping[str, str]) -> context.Context:
    """The W3C ``traceparent`` context of an incoming request, if any."""
    carrier = {key.lower(): value for key, value in headers.items()}
    return propagate.extract(
        {k: v for k, v in carrier.items() if k in {"traceparent", "tracestate"}}
    )


def current_trace_ids() -> tuple[str, str] | None:
    """(trace_id, span_id) of the active span, as hex, for log correlation."""
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return None
    return f"{span_context.trace_id:032x}", f"{span_context.span_id:016x}"
