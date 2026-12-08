"""Error monitoring (Sentry) and tracing (OpenTelemetry) — both optional and configuration driven."""

from __future__ import annotations

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import get_logger, redact

log = get_logger(__name__)


def _scrub(event, _hint):  # type: ignore[no-untyped-def]
    request = event.get("request") or {}
    for key in ("headers", "cookies", "data", "query_string"):
        if key in request:
            request[key] = redact(request[key], key)
    return event


def init_observability(app: FastAPI) -> None:
    if settings.MONITORING_DSN:
        import sentry_sdk

        sentry_sdk.init(dsn=settings.MONITORING_DSN, environment=settings.APP_ENV, send_default_pii=False,
                        traces_sample_rate=0.05, before_send=_scrub)
        log.info("sentry_enabled")
    if settings.OTEL_ENABLED:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider

        provider = TracerProvider(resource=Resource.create({"service.name": settings.OTEL_SERVICE_NAME}))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app, excluded_urls="/health/live,/health/ready")
        log.info("otel_enabled")
