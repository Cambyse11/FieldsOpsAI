"""FastAPI application factory."""

from fastapi import FastAPI

from fieldops.api import health
from fieldops.core.config import Environment, Settings, get_settings
from fieldops.core.errors import register_error_handling
from fieldops.core.logging import configure_logging

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    is_dev = settings.environment is Environment.DEVELOPMENT
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        # Interactive docs are a development convenience, not a production surface.
        docs_url="/api/docs" if is_dev else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if is_dev else None,
    )
    register_error_handling(app)
    app.include_router(health.router, prefix=API_PREFIX)
    return app


# No module-level `app`: importing this module must not read the environment.
# Run with: uvicorn fieldops.main:create_app --factory
