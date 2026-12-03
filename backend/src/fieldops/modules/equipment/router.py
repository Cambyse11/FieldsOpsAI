from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from fieldops.api.deps import SessionDep
from fieldops.api.pagination import Page, PageParams, page_params
from fieldops.auth.dependencies import require
from fieldops.auth.permissions import Permission
from fieldops.modules.documents import service as document_service
from fieldops.modules.documents.schemas import DocumentSummary
from fieldops.modules.equipment import service
from fieldops.modules.equipment.enums import EquipmentCategory, EquipmentStatus
from fieldops.modules.equipment.schemas import EquipmentDetail, EquipmentSummary, TelemetrySeries
from fieldops.modules.incidents import service as incident_service
from fieldops.modules.incidents.schemas import IncidentSummary
from fieldops.modules.users.models import User

router = APIRouter(prefix="/equipment", tags=["equipment"])

EquipmentReader = Annotated[User, Depends(require(Permission.EQUIPMENT_READ))]
Tag = Annotated[str, Path(pattern=r"^EQ-\d{3,5}$")]


@router.get("", response_model=Page[EquipmentSummary])
async def list_equipment(
    _: EquipmentReader,
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
    category: EquipmentCategory | None = None,
    status: EquipmentStatus | None = None,
    site: Annotated[str | None, Query(max_length=20)] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[EquipmentSummary]:
    return await service.list_equipment(
        session, page, category=category, status=status, site_code=site, query=q
    )


@router.get("/{tag}", response_model=EquipmentDetail)
async def get_equipment(tag: Tag, _: EquipmentReader, session: SessionDep) -> EquipmentDetail:
    return await service.get_detail(session, tag)


@router.get("/{tag}/telemetry", response_model=TelemetrySeries)
async def get_telemetry(
    tag: Tag,
    _: EquipmentReader,
    session: SessionDep,
    hours: Annotated[int, Query(ge=1, le=service.MAX_TELEMETRY_HOURS)] = 24,
    metric: Annotated[str | None, Query(pattern=r"^[a-z_]{1,40}$")] = None,
) -> TelemetrySeries:
    return await service.get_telemetry(session, tag, hours=hours, metric=metric)


@router.get("/{tag}/incidents", response_model=Page[IncidentSummary])
async def get_equipment_incidents(
    tag: Tag,
    _: Annotated[User, Depends(require(Permission.INCIDENTS_READ))],
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
) -> Page[IncidentSummary]:
    await service.get_by_tag(session, tag)  # 404 for unknown equipment
    return await incident_service.list_incidents(session, page, equipment_tag=tag)


@router.get("/{tag}/documents", response_model=Page[DocumentSummary])
async def get_equipment_documents(
    tag: Tag,
    user: Annotated[User, Depends(require(Permission.DOCUMENTS_READ))],
    session: SessionDep,
    page: Annotated[PageParams, Depends(page_params)],
) -> Page[DocumentSummary]:
    """Documents mentioning this equipment's model, filtered by the caller's clearance."""
    model_code = await service.get_model_code(session, tag)
    return await document_service.list_documents(session, user, page, model_code=model_code)
