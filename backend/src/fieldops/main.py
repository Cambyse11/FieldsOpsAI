"""FastAPI application factory."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from fieldops.ai.rag import inference
from fieldops.api import health
from fieldops.auth.api_tokens_router import router as api_tokens_router
from fieldops.auth.router import router as auth_router
from fieldops.core.config import Environment, Settings, get_settings
from fieldops.core.csrf import CsrfHeaderMiddleware
from fieldops.core.db import Database
from fieldops.core.errors import register_error_handling
from fieldops.core.headers import SecurityHeadersMiddleware
from fieldops.core.logging import configure_logging
from fieldops.core.rate_limit import SlidingWindowLimiter
from fieldops.modules.agent.router import router as agent_router
from fieldops.modules.documents.router import router as documents_router
from fieldops.modules.equipment.router import router as equipment_router
from fieldops.modules.incidents.router import router as incidents_router
from fieldops.modules.interventions.router import router as interventions_router
from fieldops.modules.observability.router import router as observability_router
from fieldops.modules.users.router import router as users_router
from fieldops.observability import tracing

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    inference.configure(settings.inference_concurrency)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if getattr(app.state, "run_manager", None) is not None:
            await app.state.run_manager.close()
        await app.state.db.dispose()
        tracing.shutdown()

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
    # Agent runs cost model tokens: bounded per user.
    app.state.agent_limiter = SlidingWindowLimiter(
        limit=settings.agent_runs_per_minute, window_seconds=60
    )
    app.state.run_manager_lock = asyncio.Lock()  # the run manager is created on first use

    app.add_middleware(CsrfHeaderMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)  # also on CSRF rejections
    register_error_handling(app)  # adds the request-id middleware last => outermost

    api = APIRouter(prefix=API_PREFIX)
    for router in (
        health.router,
        auth_router,
        api_tokens_router,
        users_router,
        equipment_router,
        incidents_router,
        interventions_router,
        documents_router,
        agent_router,
        observability_router,
    ):
        api.include_router(router)
    app.include_router(api)
    if tracing.configure_tracing(settings):
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(
            app, excluded_urls="api/v1/health", tracer_provider=tracing.provider()
        )
    return app


# No module-level `app`: importing this module must not read the environment.
# Run with: uvicorn fieldops.main:create_app --factory
