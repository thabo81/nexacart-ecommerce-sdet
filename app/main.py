"""API entry point. Run: uvicorn app.main:create_app --factory"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import Engine

from app.api.health import router as health_router
from app.api.v1 import router as v1_router
from app.api.v1.test_support import router as test_support_router
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.observability.exception_handlers import register_exception_handlers
from app.core.observability.openapi import install_openapi
from app.core.observability.request_context import RequestContextMiddleware
from app.core.observability.structured_logging import configure_logging
from app.persistence.session import create_db_engine


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        settings: Settings = app.state.settings
        if settings.app_env == "production" and settings.enable_test_support:
            raise RuntimeError("Test-support interfaces cannot be enabled in production.")
        yield
    finally:
        app.state.engine.dispose()


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    """Build the app with isolated dependencies and deterministic clock injection."""
    settings = settings or get_settings()
    configure_logging(settings)
    app = FastAPI(
        title="NexaCart API",
        version="0.0.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine or create_db_engine(settings)
    app.state.clock = clock if clock is not None else SystemClock()
    app.include_router(health_router)
    app.include_router(v1_router, prefix="/api/v1")
    if settings.app_env in {"local", "test"} and settings.enable_test_support is True:
        app.include_router(test_support_router, prefix="/api/v1")
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    install_openapi(app)
    return app
