"""OpenTelemetry tracing helpers."""


from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from shared.config import get_settings
from shared.logging import get_logger

_log = get_logger(__name__)
_TRACING_CONFIGURED = False


def setup_tracing(service_name: str | None = None) -> None:
    """Configure OTLP tracing → OTel Collector. Idempotent.

    Safe to call when collector is unavailable — spans are queued and dropped
    after exporter timeout; application keeps working.
    """
    global _TRACING_CONFIGURED
    if _TRACING_CONFIGURED:
        return

    settings = get_settings()
    name = service_name or settings.otel_service_name

    resource = Resource.create({"service.name": name})
    provider = TracerProvider(resource=resource)

    try:
        exporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint,
            insecure=True,
            timeout=5,
        )
        provider.add_span_processor(BatchSpanProcessor(exporter))
    except Exception as exc:  # noqa: BLE001
        _log.warning("OTel exporter init failed, tracing disabled: %s", exc)

    trace.set_tracer_provider(provider)
    _TRACING_CONFIGURED = True
    _log.info("Tracing configured: service=%s endpoint=%s", name, settings.otel_exporter_otlp_endpoint)


def get_tracer(name: str | None = None) -> trace.Tracer:
    """Get a tracer. setup_tracing() should be called first."""
    return trace.get_tracer(name or __name__)
