"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from fieldops.api import health
from fieldops.auth.router import router as auth_router
from fieldops.core.config import Environment, Settings, get_settings
from fieldops.core.csrf import CsrfHeaderMiddleware
from fieldops.core.db import Database
from fieldops.core.errors import register_error_handling
from fieldops.core.logging import configure_logging
from fieldops.core.rate_limit import SlidingWindowLimiter
from fieldops.modules.documents.router import router as documents_router
from fieldops.modules.equipment.router import router as equipment_router
from fieldops.modules.incidents.router import router as incidents_router
from fieldops.modules.interventions.router import router as interventions_router
from fieldops.modules.users.router import router as users_router

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        await app.state.db.dispose()

    is_dev = settings.environment is Environment.DEVELOPMENT
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        # Interactive docs are a development convenience, not a production surface.
        docs_url="/api/docs" if is_dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if is_dev else None,
    )
    app.state.settings = settings
    app.state.db = Database(settings)  # connects lazily: no I/O at construction
    app.state.login_limiters = {
        "ip": SlidingWindowLimiter(limit=20, window_seconds=60),
        "account": SlidingWindowLimiter(limit=5, window_seconds=300),
    }

    app.add_middleware(CsrfHeaderMiddleware)
    register_error_handling(app)  # adds the request-id middleware last => outermost

    api = APIRouter(prefix=API_PREFIX)
    for router in (
        health.router,
        auth_router,
        users_router,
        equipment_router,
        incidents_router,
        interventions_router,
        documents_router,
    ):
        api.include_router(router)
    app.include_router(api)
    return app


# No module-level `app`: importing this module must not read the environment.
# Run with: uvicorn fieldops.main:create_app --factory
