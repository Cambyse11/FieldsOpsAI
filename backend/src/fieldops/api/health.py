"""Liveness and readiness endpoints (public, no data exposed)."""

from typing import Literal

import structlog
from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from fieldops.api.deps import SessionDep

router = APIRouter(prefix="/health", tags=["health"])
log = structlog.get_logger(__name__)


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadinessResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unavailable"]


@router.get("/live", response_model=HealthResponse)
async def live() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse)
async def ready(session: SessionDep, response: Response) -> ReadinessResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception:  # any driver/network failure means "not ready"
        log.warning("readiness_check_failed", exc_info=True)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(status="unavailable", database="unavailable")
    return ReadinessResponse(status="ok", database="ok")
