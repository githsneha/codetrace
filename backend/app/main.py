"""CodeTrace FastAPI application entrypoint."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import SlidingWindowRateLimiter, get_client_key, redact_secrets
from app.database.sqlite import get_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.ensure_dirs()
    get_db().init_schema()
    logger.info("CodeTrace API starting (env=%s, api_prefix=%s)", settings.app_env, settings.api_prefix)
    yield
    logger.info("CodeTrace API shutting down.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="CodeTrace API",
        description="AI-Powered Software Engineering Investigation Assistant (Hybrid RAG + GraphRAG)",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    limiter = SlidingWindowRateLimiter(max_requests=settings.rate_limit_per_minute, window_seconds=60)

    @app.middleware("http")
    async def rate_limit_and_timing(request: Request, call_next):
        if request.url.path.startswith(settings.api_prefix) and not request.url.path.endswith("/health"):
            try:
                limiter.check(get_client_key(request))
            except Exception as exc:
                status_code = getattr(exc, "status_code", 429)
                detail = getattr(exc, "detail", "Rate limit exceeded.")
                return JSONResponse(status_code=status_code, content={"detail": detail})
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time-Ms"] = f"{(time.perf_counter() - start) * 1000.0:.2f}"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, redact_secrets(str(exc)))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Check backend logs for details."},
        )

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", tags=["system"])
    def root():
        return {
            "name": settings.app_name,
            "version": "1.0.0",
            "docs": "/docs",
            "api_prefix": settings.api_prefix,
        }

    return app


app = create_app()
