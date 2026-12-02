from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from fieldops.api.deps import SessionDep
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Permission
from fieldops.modules.incidents import service
from fieldops.modules.incidents.enums import IncidentStatus, IncidentType, Severity
from fieldops.modules.incidents.schemas import (
    IncidentCreate,
    IncidentDetail,
    IncidentSummary,
    IncidentUpdate,
)
from fieldops.modules.users.models import User

router = APIRouter(prefix="/incidents", tags=["incidents"])

Reference = Annotated[str, Path(pattern=r"^INC-\d{4}-\d{4,6}$")]


@router.get("", response_model=Page[IncidentSummary])
async def list_incidents(
    _: Annotated[User, Depends(require(Permission.INCIDENTS_READ))],
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
    status: IncidentStatus | None = None,
    severity: Severity | None = None,
    type: IncidentType | None = None,
    equipment: Annotated[str | None, Query(pattern=r"^EQ-\d{3,5}$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[IncidentSummary]:
    return await service.list_incidents(
        session,
        page,
        status=status,
        severity=severity,
        incident_type=type,
        equipment_tag=equipment,
        query=q,
    )


@router.post("", response_model=IncidentDetail, status_code=status.HTTP_201_CREATED)
async def create_incident(
    payload: IncidentCreate,
    user: Annotated[User, Depends(require(Permission.INCIDENTS_CREATE))],
    session: SessionDep,
) -> IncidentDetail:
    return await service.create_incident(session, payload, user)


@router.get("/{reference}", response_model=IncidentDetail)
async def get_incident(
    reference: Reference,
    _: Annotated[User, Depends(require(Permission.INCIDENTS_READ))],
    session: SessionDep,
) -> IncidentDetail:
    return await service.get_detail(session, reference)


@router.patch("/{reference}", response_model=IncidentDetail)
async def update_incident(
    reference: Reference,
    payload: IncidentUpdate,
    user: Annotated[User, Depends(require(Permission.INCIDENTS_UPDATE))],
    session: SessionDep,
) -> IncidentDetail:
    return await service.update_incident(session, reference, payload, user)
