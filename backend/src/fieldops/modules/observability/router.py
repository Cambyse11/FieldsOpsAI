from typing import Annotated

from fastapi import APIRouter, Depends, Query

from fieldops.api.deps import SessionDep
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Permission
from fieldops.modules.observability import service
from fieldops.modules.observability.schemas import RunMetrics
from fieldops.modules.users.models import User

router = APIRouter(prefix="/observability", tags=["observability"])


@router.get("/metrics", response_model=RunMetrics)
async def get_metrics(
    _: Annotated[User, Depends(require(Permission.OBSERVABILITY_READ))],
    session: SessionDep,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> RunMetrics:
    """Agent run volume, tokens, cost, latency percentiles, tool failures, approvals."""
    return await service.run_metrics(session, days)
