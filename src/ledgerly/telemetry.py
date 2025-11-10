"""Optional OpenTelemetry tracing for HTTP requests and database queries.

Install the extra (`pip install "ledgerly[otel]"`) and set LEDGERLY_OTEL_ENDPOINT to an OTLP/HTTP
collector, for example http://otel-collector:4318. Without both, tracing stays off.
"""

import logging
from typing import Any

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from ledgerly import __version__
from ledgerly.config import get_settings

log = logging.getLogger(__name__)


def setup_tracing(app: FastAPI, engine: AsyncEngine, exporter: Any = None) -> bool:
    """Instrument FastAPI and SQLAlchemy. `exporter` overrides the OTLP exporter (used in tests)."""
    settings = get_settings()
    if not settings.otel_endpoint and exporter is None:
        return False
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
    except ImportError:
        log.warning("LEDGERLY_OTEL_ENDPOINT is set but the otel extra is not installed")
        return False

    resource = Resource.create(
        {
            "service.name": settings.otel_service_name,
            "service.version": __version__,
            "deployment.environment": settings.environment,
        }
    )
    provider = TracerProvider(resource=resource)
    if exporter is None:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint = settings.otel_endpoint.rstrip("/") + "/v1/traces"
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    else:
        provider.add_span_processor(SimpleSpanProcessor(exporter))

    FastAPIInstrumentor.instrument_app(app, tracer_provider=provider, excluded_urls="health,static")
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine, tracer_provider=provider)
    app.state.tracer_provider = provider
    log.info("OpenTelemetry tracing on (service %s)", settings.otel_service_name)
    return True
