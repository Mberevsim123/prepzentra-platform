import logging
import uuid

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis import Redis
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.database import engine
from app.modules.catalogue.files.router import router as files_router
from app.modules.catalogue.router import router as catalogue_router
from app.modules.content.router import router as content_router
from app.modules.identity.errors import IdentityError
from app.modules.identity.router import router as identity_router
from app.modules.search.router import router as search_router

app = FastAPI(title="PrepZentra API", version="0.1.0")
app.include_router(identity_router)
app.include_router(catalogue_router)
app.include_router(files_router)
app.include_router(content_router)
app.include_router(search_router)
logger = logging.getLogger("prepzentra.requests")


@app.exception_handler(IdentityError)
async def identity_error(request: Request, exc: IdentityError):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Validation errors can contain passwords and tokens; never echo input.
    return JSONResponse({"detail": "Invalid request"}, status_code=422)


def rate_check(key: str, limit: int) -> bool:
    with Redis.from_url(Settings().redis_url, socket_connect_timeout=2, socket_timeout=2) as redis:
        # INCR and expiry must be atomic so a crash cannot leave a permanent block.
        count = redis.eval(
            "local n=redis.call('INCR',KEYS[1]); if n == 1 then redis.call('EXPIRE',KEYS[1],60) end; return n",
            1,
            key,
        )
        return int(count) <= limit


@app.middleware("http")
async def request_controls(request: Request, call_next):
    request.state.request_id = str(uuid.uuid4())
    path = request.url.path
    if path.startswith("/api/v1/"):
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.headers.get("origin") != Settings().allowed_origin
        ):
            return JSONResponse(
                {"detail": "Invalid origin"},
                status_code=403,
                headers={"X-Request-ID": request.state.request_id},
            )
        # Use the socket peer, never untrusted forwarded headers. Configure a trusted
        # proxy before deployment if it terminates client connections.
        peer = request.client.host if request.client else "unknown"
        group = "auth" if path.startswith("/api/v1/auth/") else "api"
        try:
            allowed = await run_in_threadpool(
                rate_check, f"rate:{group}:{peer}", 20 if group == "auth" else 120
            )
        except Exception:
            return JSONResponse(
                {"detail": "Service unavailable"},
                status_code=503,
                headers={"X-Request-ID": request.state.request_id},
            )
        if not allowed:
            return JSONResponse(
                {"detail": "Too many requests"},
                status_code=429,
                headers={"Retry-After": "60", "X-Request-ID": request.state.request_id},
            )
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store" if path.startswith("/api/v1/") else "no-cache"
    logger.info(
        "request completed",
        extra={
            "request_id": request.state.request_id,
            "method": request.method,
            "status": response.status_code,
        },
    )
    return response


@app.get("/health/live", tags=["health"])
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def ready(response: Response) -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        with Redis.from_url(
            Settings().redis_url, socket_connect_timeout=2, socket_timeout=2
        ) as redis:
            redis.ping()
    except Exception:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable"}
    return {"status": "ok"}
