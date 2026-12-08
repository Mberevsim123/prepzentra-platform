"""PrepZendra FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # noqa: F401  (register all ORM models)
from app.core.config import settings
from app.core.exceptions import install_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from app.core.observability import init_observability
from app.routers import api_routers, root_routers
from app.workers import handlers as _handlers  # noqa: F401  (register outbox consumers)


def create_app() -> FastAPI:
    configure_logging(settings.LOG_LEVEL, settings.LOG_JSON)
    docs = settings.EXPOSE_DOCS and not settings.is_production
    application = FastAPI(
        title="PrepZendra API",
        version="1.0.0",
        description="Educational resource marketplace, examination preparation and recruitment information backend.",
        openapi_url=f"{settings.API_PREFIX}/openapi.json" if docs or settings.EXPOSE_DOCS else None,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
    )
    install_exception_handlers(application)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list({o.rstrip("/") for o in settings.ALLOWED_ORIGINS}),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Idempotent-Replayed", "Retry-After"],
        max_age=600,
    )
    application.add_middleware(BodySizeLimitMiddleware)
    application.add_middleware(RequestContextMiddleware)
    for r in root_routers():
        application.include_router(r)
    for r in api_routers():
        application.include_router(r, prefix=settings.API_PREFIX)
    init_observability(application)
    return application


app = create_app()
